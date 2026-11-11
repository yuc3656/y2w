#!/usr/bin/env python
"""Y2W 阿里云 DNS DDNS 工具

用途：家庭宽带的公网 IPv6 是动态的，本脚本检测本机稳定 IPv6 地址，
并把它同步到阿里云云解析里 www.ai-y2w.com 的 AAAA 记录上。
A 记录（云服务器回退）保持不变。

用法（纯标准库，可用系统 python 直接跑，无需安装依赖）：
    python alidns_ddns.py check    # 检查 AK 权限 + 打印当前 A/AAAA 记录
    python alidns_ddns.py update   # 检测本机 IPv6 并更新 AAAA（变更时才调用写接口）

环境变量（优先级：显式环境变量 > backend/.env）：
    Y2W_DNS_ACCESS_KEY_ID
    Y2W_DNS_ACCESS_KEY_SECRET
    Y2W_DNS_DOMAIN      默认 ai-y2w.com
    Y2W_DNS_RR          默认 www
    Y2W_DNS_TTL         默认 600（云解析免费版最低 600 秒）
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

API_HOST = "https://alidns.aliyuncs.com"
API_VERSION = "2015-01-09"
PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = PROJECT_ROOT / "backend" / ".env"


# ---------------------------------------------------------------- env loading
def load_env() -> None:
    """把 backend/.env 里缺失的变量灌进 os.environ（系统环境变量优先）。"""
    if not ENV_FILE.exists():
        return
    for raw in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        if key and key not in os.environ:
            os.environ[key] = val.strip()


def cfg(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


# ---------------------------------------------------------------- ACS signing
def _pct(value: str) -> str:
    """阿里云 RPC 签名要求的百分号编码（RFC3986）。"""
    return urllib.parse.quote(str(value), safe="-_.~")


def _sign(params: dict[str, str], secret: str) -> str:
    canonical = "&".join(f"{_pct(k)}={_pct(params[k])}" for k in sorted(params))
    string_to_sign = "GET&%2F&" + _pct(canonical)
    digest = hmac.new(
        (secret + "&").encode("utf-8"),
        string_to_sign.encode("utf-8"),
        hashlib.sha1,
    ).digest()
    return base64.b64encode(digest).decode("ascii")


def call_api(action: str, extra: dict[str, str] | None = None) -> dict:
    ak = cfg("Y2W_DNS_ACCESS_KEY_ID")
    sk = cfg("Y2W_DNS_ACCESS_KEY_SECRET")
    if not ak or not sk:
        raise SystemExit("缺少 Y2W_DNS_ACCESS_KEY_ID / Y2W_DNS_ACCESS_KEY_SECRET")

    params: dict[str, str] = {
        "Action": action,
        "Version": API_VERSION,
        "Format": "JSON",
        "AccessKeyId": ak,
        "SignatureMethod": "HMAC-SHA1",
        "SignatureVersion": "1.0",
        "SignatureNonce": uuid.uuid4().hex,
        "Timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    if extra:
        params.update(extra)

    params["Signature"] = _sign(params, sk)
    query = "&".join(f"{_pct(k)}={_pct(v)}" for k, v in params.items())
    req = urllib.request.Request(f"{API_HOST}/?{query}")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:  # 阿里云错误也返回 JSON
        body = exc.read().decode("utf-8", "replace")
        try:
            return json.loads(body)
        except json.JSONDecodeError:
            raise SystemExit(f"HTTP {exc.code}: {body[:300]}")


# ---------------------------------------------------------------- local IPv6
def get_local_ipv6() -> str:
    """取本机稳定公网 IPv6。

    Windows 隐私扩展会额外生成临时地址（SuffixOrigin=Random，约 1 天轮换一次），
    这里只取 RA 下发前缀 + 非 Random 后缀的那条，即真正稳定的地址。
    """
    ps = (
        "Get-NetIPAddress -AddressFamily IPv6 "
        "| Where-Object { $_.IPAddress -notlike 'fe80*' -and $_.IPAddress -ne '::1' "
        "-and $_.PrefixOrigin -eq 'RouterAdvertisement' -and $_.SuffixOrigin -ne 'Random' } "
        "| Select-Object -ExpandProperty IPAddress | Select-Object -First 1"
    )
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
        capture_output=True,
        text=True,
        timeout=30,
    )
    addr = result.stdout.strip().splitlines()[0].strip() if result.stdout.strip() else ""
    if not addr:
        raise SystemExit("未检测到稳定的公网 IPv6 地址（请检查光猫/网卡 IPv6 是否正常）")
    return addr


# ---------------------------------------------------------------- records
def get_records(domain: str, rr: str) -> list[dict]:
    data = call_api(
        "DescribeDomainRecords",
        {"DomainName": domain, "RRKeyWord": rr, "PageSize": "100"},
    )
    records = (data.get("DomainRecords") or {}).get("Record") or []
    return [r for r in records if r.get("RR") == rr]


def check() -> None:
    domain = cfg("Y2W_DNS_DOMAIN", "ai-y2w.com")
    rr = cfg("Y2W_DNS_RR", "www")
    print(f"== 检查域名 {rr}.{domain} ==")
    try:
        records = get_records(domain, rr)
    except SystemExit as exc:
        print(f"调用失败: {exc}")
        print("（多半是 AK 没有 DNS 权限，或无此域名——需要在 RAM 里创建一个带 AliyunDNSFullAccess 的 AK）")
        raise
    if not records:
        print("未找到记录")
        return
    for r in records:
        print(f"  {r['RR']}.{r['DomainName']}  {r['Type']}  {r['Value']}  TTL={r['TTL']}")


def update(force: bool = False) -> None:
    domain = cfg("Y2W_DNS_DOMAIN", "ai-y2w.com")
    rr = cfg("Y2W_DNS_RR", "www")
    ttl = cfg("Y2W_DNS_TTL", "600")

    ipv6 = get_local_ipv6()
    print(f"本机稳定 IPv6: {ipv6}")

    aaaa = [r for r in get_records(domain, rr) if r.get("Type") == "AAAA"]
    if aaaa:
        current = aaaa[0]["Value"]
        line = f"{rr}.{domain} AAAA 当前 {current}"
        if current == ipv6 and not force:
            print(f"{line} → 无变化，跳过")
            return
        print(f"{line} → 更新为 {ipv6}")
        call_api(
            "UpdateDomainRecord",
            {"RecordId": aaaa[0]["RecordId"], "RR": rr, "Type": "AAAA", "Value": ipv6, "TTL": ttl},
        )
    else:
        print(f"{rr}.{domain} 还没有 AAAA 记录 → 新建 {ipv6}")
        call_api(
            "AddDomainRecord",
            {"DomainName": domain, "RR": rr, "Type": "AAAA", "Value": ipv6, "TTL": ttl},
        )
    print("更新完成")


def main() -> None:
    load_env()
    argv = sys.argv[1:] or ["check"]
    if argv[0] == "ip":
        # 只打印本机稳定 IPv6（手动改 DNS 时用，不需要 AK）
        print(get_local_ipv6())
    elif argv[0] == "check":
        check()
    elif argv[0] == "update":
        update(force="--force" in argv)
    else:
        raise SystemExit("用法: python alidns_ddns.py [ip|check|update] [--force]")


if __name__ == "__main__":
    main()
