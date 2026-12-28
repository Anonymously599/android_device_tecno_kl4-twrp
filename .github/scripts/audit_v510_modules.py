#!/usr/bin/env python3
"""Inventory-only V510 recovery module audit. Never modifies recovery binaries."""
from __future__ import annotations
import csv, hashlib, os, re, subprocess
from collections import Counter, defaultdict, deque
from pathlib import Path

FIRMWARE = Path("firmware")
RECOVERY = Path("recovery/root/lib/modules")
INIT_RC = Path("recovery/root/init.recovery.ums9230_KL4_go.rc")
LOAD_LIST = RECOVERY / "modules.load.recovery"
OUT = Path("audit")
EXTRACTED = Path(os.environ["RUNNER_TEMP"]) / "kl4-v510-audit" / "extracted"
EXPECTED = {
    "vendor_dlkm_a.img": "AF691D25FA1D5440A9017C513148170FF3A82D30FCD385FF65E9DE766CF5E170",
    "vendor_dlkm_b.img": "2D2D6AB672DEB0AF2693BB024C253BBD5DFD3BA85BE7CBB3D1E96AEECC061040",
    "system_dlkm_a.img": "1E9029F51B746CCA510F2A4FB232EF1C094CE653D1AB8D4214F4C7F3985E2192",
    "system_dlkm_b.img": "1E9029F51B746CCA510F2A4FB232EF1C094CE653D1AB8D4214F4C7F3985E2192",
}
CORE = ("vendor_dlkm_a", "vendor_dlkm_b", "system_dlkm_a", "system_dlkm_b")
SUFFIXES = (".ko", ".ko.xz", ".ko.gz", ".ko.zst")
TOUCHSCREEN = {"kts_sync.ko", "adaptive-ts.ko", "omnivision_td4160.ko", "chipone_icnl99xx.ko"}

def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest().upper()

def cmd(args):
    r = subprocess.run(args, capture_output=True, text=True, check=False)
    return r.stdout.strip() if r.returncode == 0 else ""

def info(path, field):
    return cmd(["modinfo", "-F", field, str(path)])

def key(value):
    name = Path(value.strip()).name
    for suffix in SUFFIXES:
        if name.endswith(suffix):
            name = name[:-len(suffix)]
            break
    if name.endswith(".ko"):
        name = name[:-3]
    return name.replace("-", "_").lower()

def pclass(path):
    n = path.stem.lower()
    if n.startswith("vendor_dlkm"): return "vendor_dlkm"
    if n.startswith("system_dlkm"): return "system_dlkm"
    if n.startswith("odm_dlkm"): return "odm_dlkm"
    if n == "vendor" or (n.startswith("vendor_") and not n.startswith("vendor_boot")): return "vendor_partition"
    if n == "odm" or (n.startswith("odm_") and not n.startswith("odm_boot")): return "odm_partition"
    if n == "product" or n.startswith("product_"): return "product_partition"
    if n.startswith("vendor_boot"): return "vendor_boot"
    if n.startswith("odm_boot"): return "odm_boot"
    return "other"

def write_csv(name, fields, rows):
    with (OUT / name).open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)

def extract_extra(image, dest):
    dest.mkdir(parents=True, exist_ok=True)
    erofs = subprocess.run(["fsck.erofs", f"--extract={dest}", str(image)], capture_output=True, text=True)
    if erofs.returncode == 0:
        return "extracted_erofs", ""
    ext = subprocess.run(["debugfs", "-R", f"rdump / {dest}", str(image)], capture_output=True, text=True)
    message = (ext.stdout + " " + ext.stderr).lower()
    invalid = any(s in message for s in ("bad magic number", "not an ext2 filesystem", "could not find valid filesystem"))
    if ext.returncode == 0 and not invalid:
        return "extracted_ext_filesystem", ""
    return "not_extracted", (erofs.stderr or ext.stderr or ext.stdout).strip().replace("\n", " ")[:500]

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    if not FIRMWARE.is_dir() or not RECOVERY.is_dir() or not INIT_RC.is_file() or not LOAD_LIST.is_file():
        raise SystemExit("Firmware checkout, recovery modules, init rc, or recovery load list is missing.")

    image_rows = []
    for filename, expected in EXPECTED.items():
        image = FIRMWARE / filename
        if not image.is_file():
            raise SystemExit(f"Required V510 image is missing: {image}")
        actual = sha256(image)
        if actual != expected:
            raise SystemExit(f"SHA-256 mismatch for {filename}: expected {expected}, got {actual}")
        image_rows.append({
            "image": filename, "partition_class": pclass(image), "bytes": image.stat().st_size,
            "sha256": actual, "expected_sha256": expected, "hash_verified": "true",
            "inspection_status": "pinned_hash_verified_and_extracted",
            "extraction_path": str(EXTRACTED / image.stem), "details": "",
        })

    roots = {name: EXTRACTED / name for name in CORE}
    for name, root in roots.items():
        if not root.is_dir():
            raise SystemExit(f"Verified DLKM image was not extracted: {name}")

    # Search any supplied full vendor/ODM/product image, supporting EROFS and ext filesystems.
    images = sorted(FIRMWARE.rglob("*.img"))
    extra_rows = []
    for image in images:
        if image.name in EXPECTED or pclass(image) not in {"vendor_partition", "odm_partition", "product_partition"}:
            continue
        label = f"{pclass(image)}:{image.stem}"
        dest = EXTRACTED / "additional" / image.stem
        status, detail = extract_extra(image, dest)
        image_rows.append({
            "image": image.relative_to(FIRMWARE).as_posix(), "partition_class": pclass(image),
            "bytes": image.stat().st_size, "sha256": sha256(image), "expected_sha256": "",
            "hash_verified": "not_pinned", "inspection_status": status,
            "extraction_path": str(dest) if status.startswith("extracted") else "", "details": detail,
        })
        if status.startswith("extracted"):
            roots[label] = dest

    full_vendor = [p for p in images if pclass(p) == "vendor_partition"]
    full_odm = [p for p in images if pclass(p) == "odm_partition"]
    coverage = [
        {"input_class":"vendor_dlkm","found":str(any(pclass(p)=="vendor_dlkm" for p in images)).lower(),
         "files":";".join(p.relative_to(FIRMWARE).as_posix() for p in images if pclass(p)=="vendor_dlkm"),
         "scope":"Vendor DLKM only; not a complete vendor partition."},
        {"input_class":"system_dlkm","found":str(any(pclass(p)=="system_dlkm" for p in images)).lower(),
         "files":";".join(p.relative_to(FIRMWARE).as_posix() for p in images if pclass(p)=="system_dlkm"),
         "scope":"System DLKM module files and kernel module indexes."},
        {"input_class":"vendor_partition","found":str(bool(full_vendor)).lower(),
         "files":";".join(p.relative_to(FIRMWARE).as_posix() for p in full_vendor),
         "scope":"Full vendor partition image(s), excluding vendor_dlkm and vendor_boot."},
        {"input_class":"odm_partition","found":str(bool(full_odm)).lower(),
         "files":";".join(p.relative_to(FIRMWARE).as_posix() for p in full_odm),
         "scope":"Full ODM partition image(s), excluding odm_dlkm and odm_boot."},
        {"input_class":"product_partition","found":str(any(pclass(p)=="product_partition" for p in images)).lower(),
         "files":";".join(p.relative_to(FIRMWARE).as_posix() for p in images if pclass(p)=="product_partition"),
         "scope":"Product partition images are searched opportunistically."},
    ]
    for kind, label in (("vendor_partition","NOT_FOUND: vendor.img / vendor_*.img"),("odm_partition","NOT_FOUND: odm.img / odm_*.img")):
        if not any(r["input_class"]==kind and r["found"]=="true" for r in coverage):
            image_rows.append({"image":label,"partition_class":kind,"bytes":0,"sha256":"",
              "expected_sha256":"","hash_verified":"not_applicable",
              "inspection_status":"not_present_in_firmware_repository","extraction_path":"",
              "details":"No matching full partition image was available to inspect."})
    write_csv("firmware-image-inventory.csv",
        ("image","partition_class","bytes","sha256","expected_sha256","hash_verified","inspection_status","extraction_path","details"),image_rows)
    write_csv("firmware-coverage.csv",("input_class","found","files","scope"),coverage)

    # Inventory all module files in the verified DLKM images, any extracted vendor/ODM images,
    # and the recovery tree.
    root_map = dict(roots)
    root_map["twrp_device_tree"] = RECOVERY
    records = []
    for source, root in root_map.items():
        if not root.is_dir(): continue
        image = source.split(":",1)[-1] if ":" in source else f"{source}.img"
        for path in sorted(root.rglob("*")):
            if path.is_file() and path.name.endswith(SUFFIXES):
                records.append({"source":source,"image":image,"module":path.name,
                    "path":path.relative_to(root).as_posix(),"sha256":sha256(path),
                    "vermagic":info(path,"vermagic"),"depends":info(path,"depends"),
                    "internal_name":info(path,"name"),"absolute_path":str(path)})
    stock = [r for r in records if r["source"] != "twrp_device_tree"]
    tree = [r for r in records if r["source"] == "twrp_device_tree"]
    if not stock or not tree: raise SystemExit("Stock or recovery module inventory is empty.")
    rank = {"vendor_dlkm_a":0,"vendor_dlkm_b":1,"system_dlkm_a":2,"system_dlkm_b":3}
    def order(r):
        s=r["source"]
        n=4 if s.startswith("vendor_partition:") else 5 if s.startswith("odm_partition:") else 6 if s.startswith("product_partition:") else rank.get(s,10)
        return n,s,r["path"]
    stock_by = defaultdict(list)
    tree_by = defaultdict(list)
    for r in stock: stock_by[key(r["module"])].append(r)
    for r in tree: tree_by[key(r["module"])].append(r)
    for values in stock_by.values(): values.sort(key=order)
    write_csv("module-manifest.csv",
        ("source","image","module","path","sha256","vermagic","depends","internal_name"),records)

    # Parse every modules.builtin index, preserving its source and path.
    builtin_rows=[]
    builtin_by=defaultdict(list)
    index_count=0
    for source,root in roots.items():
        for index in sorted(root.rglob("modules.builtin")):
            index_count += 1
            for line in index.read_text(encoding="utf-8",errors="replace").splitlines():
                entry=line.strip()
                if not entry or entry.startswith("#"): continue
                name=Path(entry).name
                row={"source":source,"index_path":index.relative_to(root).as_posix(),
                     "module_path":entry,"module":name,"module_key":key(name)}
                builtin_rows.append(row)
                builtin_by[row["module_key"]].append(row)
    if not index_count: raise SystemExit("No modules.builtin index found in verified system_dlkm images.")
    write_csv("builtin-module-manifest.csv",
        ("source","index_path","module_path","module","module_key"),builtin_rows)

    load_names=[line.strip() for line in LOAD_LIST.read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.lstrip().startswith("#")]
    if len(load_names)!=len(set(load_names)): raise SystemExit("modules.load.recovery contains duplicate entries.")
    init_text=INIT_RC.read_text(encoding="utf-8")
    explicit={Path(p).name for p in re.findall(r"(?m)^\s*insmod\s+([^\s#]+)",init_text)}
    if not TOUCHSCREEN.issubset(explicit):
        raise SystemExit(f"Expected touchscreen init insmod directives missing: {sorted(TOUCHSCREEN-explicit)}")
    load_keys={key(n) for n in load_names}
    explicit_keys={key(n) for n in explicit}
    names_by_key=defaultdict(set)
    for name in load_names|set() if False else load_names: names_by_key[key(name)].add(name)
    for name in explicit: names_by_key[key(name)].add(name)

    audit_rows=[]
    replacement_rows=[]
    unresolved_rows=[]
    for k in sorted(names_by_key):
        name=sorted(names_by_key[k])[0]
        t=tree_by.get(k,[None])[0]
        candidates=stock_by.get(k,[])
        s=candidates[0] if candidates else None
        b=builtin_by.get(k,[])
        classification=("stock_module_and_builtin_index_conflict" if s and b else
                        "stock_module_available" if s else
                        "kernel_builtin" if b else
                        "unresolved_in_available_firmware_inputs")
        if s and t:
            replacement_rows.append({
                "module":name,"recovery_tree_path":t["path"],"recovery_tree_sha256":t["sha256"],
                "recovery_tree_vermagic":t["vermagic"],"stock_source":s["source"],"stock_image":s["image"],
                "stock_path":s["path"],"stock_sha256":s["sha256"],"stock_vermagic":s["vermagic"],
                "stock_depends":s["depends"],"stock_internal_name":s["internal_name"],
                "tree_internal_name":t["internal_name"],
                "candidate_status":"stock_counterpart_found_pending_kernel_and_dependency_validation"})
        if classification=="unresolved_in_available_firmware_inputs":
            unresolved_rows.append({"module":name,"recovery_tree_path":t["path"] if t else "",
                "full_vendor_image_available":str(bool(full_vendor)).lower(),
                "full_odm_image_available":str(bool(full_odm)).lower(),
                "classification":classification,
                "interpretation":"Not found in supplied DLKM module files or modules.builtin indexes. Absence from complete firmware is not established when full vendor/ODM images are unavailable."})
        audit_rows.append({
            "module":name,"loaded_by_modules_load_recovery":str(k in load_keys).lower(),
            "explicit_init_insmod":str(k in explicit_keys).lower(),
            "recovery_tree_path":t["path"] if t else "",
            "recovery_tree_sha256":t["sha256"] if t else "",
            "recovery_tree_vermagic":t["vermagic"] if t else "",
            "stock_source":s["source"] if s else "","stock_image":s["image"] if s else "",
            "stock_path":s["path"] if s else "","stock_sha256":s["sha256"] if s else "",
            "stock_vermagic":s["vermagic"] if s else "","stock_depends":s["depends"] if s else "",
            "stock_internal_name":s["internal_name"] if s else "",
            "stock_counterpart_count":len(candidates),
            "builtin_sources":";".join(sorted({r["source"] for r in b})),
            "builtin_paths":";".join(sorted({r["module_path"] for r in b})),
            "classification":classification,"replacement_candidate":str(bool(s and t)).lower()})
    write_csv("recovery-load-audit.csv",
        ("module","loaded_by_modules_load_recovery","explicit_init_insmod","recovery_tree_path",
         "recovery_tree_sha256","recovery_tree_vermagic","stock_source","stock_image","stock_path",
         "stock_sha256","stock_vermagic","stock_depends","stock_internal_name","stock_counterpart_count",
         "builtin_sources","builtin_paths","classification","replacement_candidate"),audit_rows)
    write_csv("replacement-manifest.csv",
        ("module","recovery_tree_path","recovery_tree_sha256","recovery_tree_vermagic","stock_source",
         "stock_image","stock_path","stock_sha256","stock_vermagic","stock_depends","stock_internal_name",
         "tree_internal_name","candidate_status"),replacement_rows)
    write_csv("unresolved-module-review.csv",
        ("module","recovery_tree_path","full_vendor_image_available","full_odm_image_available",
         "classification","interpretation"),unresolved_rows)

    # The two configuration mechanisms overlap statically; runtime load order is not tested.
    mechanism=[]
    for k in sorted(load_keys|explicit_keys):
        name=sorted(names_by_key[k])[0]
        a=k in load_keys; b=k in explicit_keys
        mechanism.append({"module":name,"modules_load_recovery":str(a).lower(),
            "init_rc_insmod_on_boot":str(b).lower(),
            "configuration_overlap":"both_configured" if a and b else "modules_load_recovery_only" if a else "init_insmod_only",
            "runtime_execution_verified":"false",
            "runtime_note":"Static configuration only; device-side load order and duplicate-load result were not tested."})
    write_csv("load-mechanism-audit.csv",
        ("module","modules_load_recovery","init_rc_insmod_on_boot","configuration_overlap",
         "runtime_execution_verified","runtime_note"),mechanism)

    # Dependency closure now resolves dependencies to stock modules, built-ins, or unresolved.
    closure=[]
    for root_name in sorted(TOUCHSCREEN):
        queue=deque([(root_name,0)])
        seen=set()
        while queue:
            name,depth=queue.popleft()
            k=key(name)
            if k in seen: continue
            seen.add(k)
            s=stock_by.get(k,[None])[0]
            b=builtin_by.get(k,[])
            status="stock_module_and_builtin_index_conflict" if s and b else "stock_module_available" if s else "kernel_builtin" if b else "unresolved_in_available_firmware_inputs"
            closure.append({"root_module":root_name,"module":name,"depth":depth,
                "stock_source":s["source"] if s else "","stock_path":s["path"] if s else "",
                "stock_sha256":s["sha256"] if s else "","stock_vermagic":s["vermagic"] if s else "",
                "builtin_sources":";".join(sorted({r["source"] for r in b})),"result":status})
            if s:
                for dep in filter(None,(x.strip() for x in s["depends"].split(","))):
                    if key(dep) not in seen: queue.append((dep,depth+1))
    write_csv("explicit-load-dependency-closure.csv",
        ("root_module","module","depth","stock_source","stock_path","stock_sha256",
         "stock_vermagic","builtin_sources","result"),closure)

    # Compare modules by family across both slots.
    pairs=[]
    for family,a_src,b_src in (("vendor_dlkm","vendor_dlkm_a","vendor_dlkm_b"),
                               ("system_dlkm","system_dlkm_a","system_dlkm_b")):
        keys={key(r["module"]) for r in records if r["source"] in {a_src,b_src}}
        for k in sorted(keys):
            a=next((r for r in records if r["source"]==a_src and key(r["module"])==k),None)
            b=next((r for r in records if r["source"]==b_src and key(r["module"])==k),None)
            pairs.append({"partition_family":family,"module":(a or b)["module"],
                "slot_a_sha256":a["sha256"] if a else "","slot_b_sha256":b["sha256"] if b else "",
                "byte_identical":str(bool(a and b and a["sha256"]==b["sha256"])).lower()})
    write_csv("vendor-dlkm-slot-comparison.csv",
        ("partition_family","module","slot_a_sha256","slot_b_sha256","byte_identical"),pairs)

    layout=[]
    for source,root in roots.items():
        md=root/"lib/modules"; layout.append(f"[{source}]")
        if not md.is_dir(): layout.append("lib/modules: MISSING"); continue
        layout.extend(sorted(p.name for p in md.iterdir() if p.is_file()))
        bi=md/"modules.builtin"
        if bi.is_file():
            layout.append("modules.builtin entries: "+str(sum(bool(x.strip()) for x in bi.read_text(encoding="utf-8",errors="replace").splitlines())))
    (OUT/"stock-module-layout.txt").write_text("\n".join(layout)+"\n",encoding="utf-8")

    counts=Counter(r["classification"] for r in audit_rows)
    overlap=sum(r["configuration_overlap"]=="both_configured" for r in mechanism)
    sys_hash=[r["sha256"] for r in image_rows if r["image"] in {"system_dlkm_a.img","system_dlkm_b.img"}]
    summary=[
        "# KL4 V510 recovery module compatibility audit","",
        "Inventory only: no recovery binary, init configuration, or device partition was modified.","",
        "## Verified inputs","",
        f"- Four pinned DLKM image hashes verified: {len(EXPECTED)}/4.",
        f"- system_dlkm A/B image hashes identical: {str(len(sys_hash)==2 and sys_hash[0]==sys_hash[1]).lower()}.",
        f"- Full vendor partition supplied: {str(bool(full_vendor)).lower()}.",
        f"- Full ODM partition supplied: {str(bool(full_odm)).lower()}.",
        "- vendor_dlkm is not a substitute for the full vendor partition.","",
        "## Recovery load classification","",
        f"- Recovery load targets audited: {len(audit_rows)}.",
        f"- Stock module files available: {counts.get('stock_module_available',0)}.",
        f"- Kernel built-ins identified: {counts.get('kernel_builtin',0)}.",
        f"- Stock-file/built-in index conflicts: {counts.get('stock_module_and_builtin_index_conflict',0)}.",
        f"- Unresolved within supplied firmware inputs: {counts.get('unresolved_in_available_firmware_inputs',0)}.",
        f"- Exact stock counterpart candidates: {len(replacement_rows)}.",
        "",
        "The replacement manifest identifies exact stock files and SHA-256 values. It is not approval to load them; kernel compatibility, symbol versions, dependency closure, and recovery load order still require validation.","",
        "## Load mechanism overlap","",
        f"- Targets configured in both modules.load.recovery and init.rc insmod: {overlap}.",
        "- Static configuration only; runtime order and duplicate-load behavior were not tested.","",
        "## Coverage limitation","",
        "Unresolved means not found in the extracted DLKM module files or supplied modules.builtin indexes. Since full vendor.img and odm.img are not supplied here, this does not prove absence from complete V510 firmware.","",
        "See firmware-coverage.csv, firmware-image-inventory.csv, builtin-module-manifest.csv, replacement-manifest.csv, and unresolved-module-review.csv."
    ]
    (OUT/"audit-summary.md").write_text("\n".join(summary)+"\n",encoding="utf-8")
    print(f"DLKM image hashes verified: {len(EXPECTED)}/4")
    print(f"Stock modules inventoried: {len(stock)}; recovery modules inventoried: {len(tree)}")
    print(f"modules.builtin entries: {len(builtin_rows)}; recovery load targets: {len(audit_rows)}")
    print(f"Classification counts: {dict(counts)}")
    print(f"Stock replacement candidates: {len(replacement_rows)}; unresolved in supplied inputs: {len(unresolved_rows)}")
    print(f"Targets configured in both load mechanisms: {overlap}")
    print(f"Full vendor image available: {bool(full_vendor)}; full ODM image available: {bool(full_odm)}")

if __name__ == "__main__":
    main()
