"""Facts for Settings > About. Pure Python, reads /etc, /proc, /run only."""
import json
import os
import platform

VERSION_FILES = ("/usr/share/altura/VERSION", "/etc/altura/VERSION")
BRAND_JSON = "/run/altura/brand.json"


def parse_os_release(text):
    out = {}
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
            value = value.replace('\\"', '"').replace("\\$", "$").replace("\\`", "`").replace("\\\\", "\\")
        out[key.strip()] = value
    return out


def _read(path, limit=1 << 16):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read(limit)
    except OSError:
        return ""


def os_release(paths=("/etc/os-release", "/usr/lib/os-release")):
    if os.environ.get("ALTURA_OS_RELEASE"):  # test/screenshot override
        paths = (os.environ["ALTURA_OS_RELEASE"],)
    for p in paths:
        text = _read(p)
        if text:
            return parse_os_release(text)
    return {}


def altura_version(paths=VERSION_FILES):
    for p in paths:
        v = _read(p).strip()
        if v:
            return v.splitlines()[0].strip()
    return ""


def parse_cpuinfo(text):
    model, count = "", 0
    for line in (text or "").splitlines():
        if line.startswith("processor"):
            count += 1
        elif line.startswith("model name") and not model:
            model = line.partition(":")[2].strip()
    return model, count


def parse_meminfo_kib(text):
    for line in (text or "").splitlines():
        if line.startswith("MemTotal:"):
            parts = line.split()
            if len(parts) >= 2 and parts[1].isdigit():
                return int(parts[1])
    return 0


def human_bytes(n):
    units = ["B", "KB", "MB", "GB", "TB"]
    f, i = float(n), 0
    while f >= 1024 and i < len(units) - 1:
        f /= 1024.0
        i += 1
    return f"{f:.1f} {units[i]}" if i else f"{int(f)} B"


def brand_info(path=None):
    """vendor/product/logo_source written at boot by altura-brandglass, or {}."""
    text = _read(path or os.environ.get("ALTURA_BRAND_JSON") or BRAND_JSON)
    if not text:
        return {}
    try:
        data = json.loads(text)
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    out = {}
    for key in ("vendor", "product", "logo_source"):
        val = data.get(key)
        if isinstance(val, str):
            out[key] = val.strip()[:128]
    return out


def collect():
    osr = os_release()
    model, cpus = parse_cpuinfo(_read("/proc/cpuinfo", 1 << 20))
    mem = parse_meminfo_kib(_read("/proc/meminfo"))
    uname = platform.uname()
    return {
        "name": osr.get("PRETTY_NAME") or osr.get("NAME") or "Altura OS",
        "os_release": osr,
        "version": altura_version() or osr.get("VERSION_ID", ""),
        "kernel": f"{uname.system} {uname.release}",
        "machine": uname.machine,
        "cpu": f"{model} ({cpus} threads)" if model else (f"{cpus} CPUs" if cpus else "Unknown"),
        "memory": human_bytes(mem * 1024) if mem else "Unknown",
        "brand": brand_info(),
        "hostname": uname.node,
    }
