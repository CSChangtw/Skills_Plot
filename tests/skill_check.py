#!/usr/bin/env python3
"""skill_check.py — Doc-to-Skill 封裝前檢核（依專案文件〈skill-creator 整合規則〉第五節）"""
import re, sys, zipfile
from pathlib import Path
ALLOWED_KEYS = {"name", "description", "license", "allowed-tools", "metadata", "compatibility"}
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
JUNK_NAMES = {".DS_Store", "Thumbs.db"}
JUNK_DIRS = {"__pycache__", "__MACOSX", "node_modules", ".git"}
BAN = {".docx", ".xlsx", ".pptx", ".doc", ".xls", ".ppt", ".zip", ".rar", ".7z", ".ts", ".r", ".sql", ".pyc"}
NET = ("requests.", "urllib.request", "http.client", "socket.", "httpx", "aiohttp")
def parse(text):
    m = re.match(r"^---\r?\n(.*?)\r?\n---", text, re.DOTALL)
    if not m: return None
    fm, key = {}, None
    for line in m.group(1).splitlines():
        if not line.strip() or line.lstrip().startswith("#"): continue
        km = re.match(r"^([A-Za-z][\w-]*):\s*(.*)$", line)
        if km and not line.startswith((" ", "\t")):
            key, val = km.group(1), km.group(2).strip()
            fm[key] = "" if val in (">", "|", ">-", "|-") else val.strip("'\"")
        elif key: fm[key] = (fm[key] + " " + line.strip()).strip()
    return fm
def check(d, gemini):
    err, warn = [], []; md = d / "SKILL.md"
    if not md.is_file(): return ["根目錄缺 SKILL.md"], warn, None
    text = md.read_text(encoding="utf-8"); fm = parse(text)
    if fm is None: return ["缺 frontmatter"], warn, None
    if set(fm) - ALLOWED_KEYS: err.append(f"不允許的鍵：{set(fm)-ALLOWED_KEYS}")
    name, desc = fm.get("name", ""), fm.get("description", "")
    if not NAME_RE.match(name) or len(name) > 64: err.append("name 格式錯誤")
    if not desc: err.append("缺 description")
    if len(desc) > 1024: err.append(f"description {len(desc)} 字元")
    if "<" in desc or ">" in desc: err.append("description 含角括號")
    if not re.search(r"使用時機|Use when", desc): warn.append("未見使用時機")
    if re.search(r"我可以|你可以", desc): warn.append("應為第三人稱")
    if text.count("\n") + 1 > 500: warn.append("SKILL.md 超過 500 行")
    if gemini and len(text) > 12000: warn.append(f"Gemini 版 {len(text)} 字元，應精簡")
    for ref in sorted(set(re.findall(r"((?:references|scripts|assets)/[\w./-]+\.\w+)", text))):
        if not (d / ref).exists(): err.append(f"引用的 {ref} 不存在")
    files = [p for p in d.rglob("*") if p.is_file()]
    for p in files:
        rel = p.relative_to(d)
        if p.name in JUNK_NAMES or set(rel.parts) & JUNK_DIRS or p.suffix == ".pyc": err.append(f"應清除：{rel}"); continue
        if p.suffix == ".md" and p.name != "SKILL.md":
            s = p.read_text(encoding="utf-8")
            if s.count("\n") > 300 and not re.search(r"目錄|Contents|TOC", s[:2000]): warn.append(f"{rel} 無目錄")
        if gemini:
            if p.suffix.lower() in BAN: err.append(f"不接受類型：{rel}")
            if re.search(r"[^\x00-\x7f]", str(rel)): err.append(f"檔名非 ASCII：{rel}")
            if p.suffix == ".py" and any(h in p.read_text(encoding="utf-8") for h in NET): err.append(f"{rel} 疑似連網")
    if gemini:
        if sum(p.relative_to(d).parts[0] == "references" for p in files) > 10: warn.append("references 超過 10")
        if d.name != name: err.append("資料夾名與 name 不一致")
        for k in ("缺漏資訊", "常見錯誤"):
            if k not in text: err.append(f"缺「{k}」區塊")
    if sum(p.stat().st_size for p in files) > 100 * 1024 * 1024: err.append("超過 100 MB")
    return err, warn, name
if __name__ == "__main__":
    d = Path([a for a in sys.argv[1:] if not a.startswith("--")][0]).resolve()
    e, w, n = check(d, "--gemini" in sys.argv)
    for x in w: print("⚠", x)
    for x in e: print("✗", x)
    if e: sys.exit(1)
    print("✓ 檢核通過")
    if "--zip" in sys.argv:
        out = d.parent / f"{n}.zip"
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(d.rglob("*")):
                r = p.relative_to(d)
                if p.is_file() and r.parts[0] != "evals": z.write(p, Path(n) / r)
        assert zipfile.ZipFile(out).testzip() is None; print("已打包", out)
