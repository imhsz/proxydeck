from __future__ import annotations

import base64
import hashlib
import ipaddress
import json
import os
import platform
import re
import socket
import sqlite3
import sys
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

import httpx
import psutil
import yaml
from fastapi import HTTPException, status

from .database import loads

CONFIG_TYPE_NAMES = {1: "vmess", 3: "shadowsocks", 5: "vless", 6: "trojan"}
MULTIPLIER_RE = re.compile(r"x(\d+(?:\.\d+)?)", re.IGNORECASE)
MAX_SUBSCRIPTION_BYTES = 5 * 1024 * 1024


def mask_address(address: str) -> str:
    address = (address or "").strip()
    if not address:
        return "—"
    try:
        parsed = ipaddress.ip_address(address)
        parts = str(parsed).split(".")
        return f"{parts[0]}.*.*.{parts[-1]}" if parsed.version == 4 else f"{parts[0]}::*{parts[-1]}"
    except ValueError:
        labels = address.split(".")
        if len(labels) >= 3:
            return f"{labels[0]}***{labels[-1]}"
        if len(address) > 18:
            return address[:10] + "***" + address[-5:]
        return address


def derive_tags(remark: str) -> list[str]:
    tags: list[str] = []
    lowered = remark.lower()
    for keyword, tag in (
        ("下载专用", "下载"), ("download", "下载"), ("iepl", "IEPL"),
        ("x0.01", "低倍率"), ("x0.8", "低倍率"),
    ):
        if keyword in lowered and tag not in tags:
            tags.append(tag)
    return tags


def derive_multiplier(remark: str) -> float | None:
    match = MULTIPLIER_RE.search(remark)
    return float(match.group(1)) if match else None


def stable_key(subscription_id: int, item: dict[str, Any]) -> str:
    identity = "|".join(
        str(item.get(field) or "")
        for field in ("source_index_id", "remark", "protocol", "address", "port", "id", "password")
    )
    return hashlib.sha256(f"{subscription_id}:{identity}".encode()).hexdigest()[:24]


def normalize_node(subscription_id: int, item: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(item)
    normalized.setdefault("network", "raw")
    normalized.setdefault("tls", "none")
    normalized["key"] = stable_key(subscription_id, normalized)
    normalized["tags"] = derive_tags(normalized.get("remark", ""))
    normalized["multiplier"] = derive_multiplier(normalized.get("remark", ""))
    normalized["masked_address"] = mask_address(normalized.get("address", ""))
    return normalized


def default_local_sources() -> list[dict[str, str]]:
    system = platform.system()
    home = Path.home()
    v2rayn = [Path(os.getenv("PROXYDECK_V2RAYN_DB", ""))] if os.getenv("PROXYDECK_V2RAYN_DB") else []
    clash = [Path(os.getenv("PROXYDECK_CLASH_CONFIG", ""))] if os.getenv("PROXYDECK_CLASH_CONFIG") else []
    if system == "Windows":
        appdata = Path(os.getenv("APPDATA", home / "AppData/Roaming"))
        v2rayn += [appdata / "v2rayN/guiNDB.db", Path("D:/Program Files/v2rayN-windows-64/guiConfigs/guiNDB.db")]
        clash += [appdata / "clash/config.yaml", appdata / "mihomo/config.yaml"]
    elif system == "Darwin":
        v2rayn += [home / "Library/Application Support/v2rayN/guiConfigs/guiNDB.db"]
        clash += [home / ".config/clash/config.yaml", home / ".config/mihomo/config.yaml"]
    else:
        v2rayn += [home / ".config/v2rayN/guiNDB.db"]
        clash += [home / ".config/clash/config.yaml", home / ".config/mihomo/config.yaml"]
    sources = []
    for path in v2rayn:
        if path and path.is_file():
            sources.append({"kind": "local_v2rayn", "name": "本机 v2rayN 节点库", "location": str(path.resolve())})
    for path in clash:
        if path and path.is_file():
            sources.append({"kind": "local_clash", "name": "本机 Clash 配置", "location": str(path.resolve())})
    return sources


def parse_v2rayn_db(path: str | Path, subscription_id: int) -> list[dict[str, Any]]:
    database = Path(path).expanduser().resolve()
    if not database.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "v2rayN 配置库不存在")
    connection = sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)
    try:
        columns = {
            row[1]
            for row in connection.execute('PRAGMA table_info("ProfileItem")')
        }
        if not columns:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "不是有效的 v2rayN 配置库")
        optional = lambda name: f'"{name}"' if name in columns else "NULL"  # noqa: E731
        select = ", ".join(
            [
                '"IndexId"', '"Remarks"', '"ConfigType"', '"Address"', '"Port"',
                optional("Password"), optional("Network"), optional("StreamSecurity"),
                optional("Sni"), optional("ProtoExtra"), optional("TransportExtra"),
            ]
        )
        rows = connection.execute(f"SELECT {select} FROM ProfileItem").fetchall()
    finally:
        connection.close()
    nodes: list[dict[str, Any]] = []
    for row in rows:
        (
            index_id, remark, config_type, address, port, credential,
            network, tls, sni, proto_extra_text, transport_extra_text,
        ) = row
        protocol = CONFIG_TYPE_NAMES.get(config_type)
        if not protocol:
            continue
        proto_extra = loads(proto_extra_text or "", {}) or {}
        _ = loads(transport_extra_text or "", {}) or {}
        item: dict[str, Any] = {
            "source_index_id": index_id,
            "remark": remark or f"节点 {index_id}",
            "protocol": protocol,
            "address": address or "",
            "port": int(port or 0),
            "network": (network or "raw").strip() or "raw",
            "tls": tls or "none",
            "sni": sni or "",
        }
        if protocol == "vmess":
            item.update(
                id=credential or "",
                alter_id=int(proto_extra.get("AlterId") or 0),
                security=proto_extra.get("VmessSecurity") or "auto",
            )
        elif protocol == "shadowsocks":
            item.update(method=proto_extra.get("SsMethod") or "", password=credential or "")
        elif protocol == "vless":
            item.update(
                id=credential or "",
                flow=proto_extra.get("Flow") or "",
                encryption=proto_extra.get("VlessEncryption") or "none",
            )
        elif protocol == "trojan":
            item.update(password=credential or "")
        nodes.append(normalize_node(subscription_id, item))
    return nodes


def _parse_clash_proxy(item: dict[str, Any], subscription_id: int) -> dict[str, Any] | None:
    protocol = str(item.get("type") or "").lower()
    protocol = {"ss": "shadowsocks", "ssr": "shadowsocks"}.get(protocol, protocol)
    if protocol not in {"vmess", "shadowsocks", "vless", "trojan"}:
        return None
    node: dict[str, Any] = {
        "remark": str(item.get("name") or "未命名节点"),
        "protocol": protocol,
        "address": str(item.get("server") or ""),
        "port": int(item.get("port") or 0),
        "network": str(item.get("network") or item.get("type") or "raw"),
        "tls": "tls" if item.get("tls") else "none",
        "sni": str(item.get("servername") or item.get("sni") or ""),
        "path": str(item.get("path") or ""),
        "host": str(item.get("host") or item.get("ws-opts", {}).get("headers", {}).get("Host") or ""),
    }
    if protocol == "vmess":
        node.update(id=str(item.get("uuid") or ""), alter_id=int(item.get("alterId") or 0), security=str(item.get("cipher") or "auto"))
    elif protocol == "shadowsocks":
        node.update(method=str(item.get("cipher") or ""), password=str(item.get("password") or ""))
    elif protocol == "vless":
        node.update(id=str(item.get("uuid") or ""), flow=str(item.get("flow") or ""), encryption=str(item.get("encryption") or "none"))
    else:
        node.update(password=str(item.get("password") or ""))
    return normalize_node(subscription_id, node)


def parse_clash_yaml(text: str, subscription_id: int) -> list[dict[str, Any]]:
    data = yaml.safe_load(text) or {}
    if not isinstance(data, dict):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Clash 配置格式错误")
    proxies = data.get("proxies") or []
    if not isinstance(proxies, list):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Clash proxies 必须是列表")
    return [node for item in proxies if isinstance(item, dict) if (node := _parse_clash_proxy(item, subscription_id))]


def _decode_base64(text: str) -> str:
    padded = text + "=" * (-len(text) % 4)
    for decoder in (base64.b64decode, base64.urlsafe_b64decode):
        try:
            return decoder(padded).decode("utf-8", errors="replace")
        except Exception:
            continue
    return ""


def parse_share_links(text: str, subscription_id: int) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("vmess://"):
            decoded = _decode_base64(line[8:])
            try:
                data = json.loads(decoded)
            except json.JSONDecodeError:
                continue
            item = {
                "remark": data.get("ps") or "VMess",
                "protocol": "vmess",
                "address": data.get("add") or "",
                "port": int(data.get("port") or 0),
                "id": data.get("id") or "",
                "alter_id": int(data.get("aid") or 0),
                "security": data.get("scy") or "auto",
                "network": data.get("net") or "raw",
                "tls": data.get("tls") or "none",
                "sni": data.get("sni") or "",
                "host": data.get("host") or "",
                "path": data.get("path") or "",
            }
        elif line.startswith(("vless://", "trojan://")):
            parsed = urlsplit(line)
            query = parse_qs(parsed.query)
            protocol = "vless" if line.startswith("vless://") else "trojan"
            try:
                port = int(parsed.port or 0)
            except ValueError:
                continue
            item = {
                "remark": unquote(parsed.fragment or protocol),
                "protocol": protocol,
                "address": parsed.hostname or "",
                "port": port,
                "network": query.get("type", ["raw"])[0],
                "tls": "tls" if query.get("security", ["none"])[0] != "none" else "none",
                "sni": query.get("sni", [""])[0],
                "path": query.get("path", [""])[0],
                "host": query.get("host", [""])[0],
            }
            if protocol == "vless":
                item.update(id=unquote(parsed.username or ""), flow=query.get("flow", [""])[0], encryption="none")
            else:
                item.update(password=unquote(parsed.username or ""))
        elif line.startswith("ss://"):
            parsed = urlsplit(line)
            try:
                port = int(parsed.port or 0)
            except ValueError:
                continue
            userinfo = unquote(parsed.username or "")
            if ":" not in userinfo and parsed.username:
                userinfo = _decode_base64(parsed.username)
            method, _, password = userinfo.partition(":")
            item = {
                "remark": unquote(parsed.fragment or "Shadowsocks"),
                "protocol": "shadowsocks",
                "address": parsed.hostname or "",
                "port": port,
                "method": method,
                "password": password,
            }
        else:
            continue
        nodes.append(normalize_node(subscription_id, item))
    return nodes


def parse_subscription_text(text: str, subscription_id: int) -> list[dict[str, Any]]:
    stripped = text.lstrip()
    if stripped.startswith("{") or stripped.startswith("proxies:"):
        return parse_clash_yaml(text, subscription_id)
    nodes = parse_share_links(text, subscription_id)
    if nodes:
        return nodes
    decoded = _decode_base64(stripped)
    if decoded and decoded != stripped:
        nodes = parse_share_links(decoded, subscription_id)
        if nodes:
            return nodes
        return parse_clash_yaml(decoded, subscription_id)
    raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "无法识别订阅内容格式")


def _reject_private_url(url: str) -> None:
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "订阅链接必须是无凭证的 http/https URL")
    if os.getenv("PROXYDECK_ALLOW_PRIVATE_SUBSCRIPTION_URLS", "").lower() in {"1", "true", "yes"}:
        return
    try:
        address = ipaddress.ip_address(parsed.hostname)
    except ValueError:
        try:
            resolved = socket.gethostbyname(parsed.hostname)
            address = ipaddress.ip_address(resolved)
        except (OSError, ValueError):
            return
    if address.is_private or address.is_loopback or address.is_link_local:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "默认禁止私网订阅地址")


def fetch_subscription(url: str) -> tuple[str, str]:
    _reject_private_url(url)
    try:
        response = httpx.get(
            url,
            timeout=20,
            follow_redirects=True,
            max_redirects=3,
            headers={"User-Agent": "ProxyDeck/1.2"},
            trust_env=False,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "订阅下载失败") from exc
    if response.status_code != 200:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"订阅返回 HTTP {response.status_code}")
    content = response.content
    if len(content) > MAX_SUBSCRIPTION_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "订阅内容超过 5 MB")
    return content.decode("utf-8", errors="replace"), hashlib.sha256(content).hexdigest()


def build_xray_config(node: dict[str, Any], listen_port: int) -> dict[str, Any]:
    protocol = node.get("protocol")
    address = str(node.get("address") or "").strip()
    port = int(node.get("port") or 0)
    if not address or not 1 <= port <= 65535:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "节点缺少有效地址或端口")
    settings: dict[str, Any] = {"address": address, "port": port}
    if protocol == "vmess":
        settings.update(
            id=node.get("id") or "",
            alterId=int(node.get("alter_id") or 0),
            security=node.get("security") or "auto",
        )
        if not settings["id"]:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "VMess 节点缺少 UUID")
    elif protocol == "shadowsocks":
        settings.update(
            method=node.get("method") or "",
            password=node.get("password") or "",
            level=0,
            ota=False,
        )
        if not settings["method"] or not settings["password"]:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Shadowsocks 节点缺少加密方式或密码")
    elif protocol == "vless":
        settings.update(id=node.get("id") or "", flow=node.get("flow") or "", encryption="none")
        if not settings["id"]:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "VLESS 节点缺少 UUID")
    elif protocol == "trojan":
        settings.update(password=node.get("password") or "")
        if not settings["password"]:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Trojan 节点缺少密码")
    else:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"暂不支持协议 {protocol}")
    stream: dict[str, Any] = {
        "network": node.get("network") or "raw",
        "security": "tls" if str(node.get("tls") or "none").lower() not in {"", "none", "0", "false"} else "none",
    }
    if stream["security"] == "tls":
        stream["tlsSettings"] = {"serverName": node.get("sni") or ""}
    if stream["network"] == "ws":
        stream["wsSettings"] = {
            "path": node.get("path") or "/",
            "headers": {"Host": node.get("host") or ""},
        }
    return {
        "log": {"loglevel": "warning"},
        "inbounds": [
            {
                "tag": "proxy-in",
                "listen": "127.0.0.1",
                "port": listen_port,
                "protocol": "http",
                "settings": {"auth": "noauth", "udp": False},
            }
        ],
        "outbounds": [
            {"tag": "proxy", "protocol": protocol, "settings": settings, "streamSettings": stream},
            {"tag": "direct", "protocol": "freedom"},
            {"tag": "block", "protocol": "blackhole"},
        ],
        "routing": {
            "rules": [
                {"type": "field", "inboundTag": ["proxy-in"], "outboundTag": "proxy"},
                {"type": "field", "ip": ["geoip:private"], "outboundTag": "direct"},
            ]
        },
    }


def find_xray_executable() -> str | None:
    configured = os.getenv("PROXYDECK_XRAY_PATH")
    if configured and Path(configured).is_file():
        return str(Path(configured).resolve())
    try:
        for process in psutil.process_iter(["name", "exe"]):
            name = (process.info.get("name") or "").lower()
            if name in {"xray", "xray.exe"}:
                executable = process.info.get("exe")
                if executable and Path(executable).is_file():
                    return executable
    except (psutil.Error, OSError):
        pass
    home = Path.home()
    candidates = [
        Path("D:/Program Files/v2rayN-windows-64/bin/xray/xray.exe"),
        home / "Library/Application Support/v2rayN/bin/xray/xray",
        home / ".local/bin/xray",
    ]
    return str(next((path for path in candidates if path.is_file()), "")) or None
