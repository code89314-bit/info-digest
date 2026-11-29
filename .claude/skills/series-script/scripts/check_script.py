"""Check an episode: spoken length, speaker share, turn rules, and numbers missing from the fact cards.
usage: python check_script.py <week_dir> <n>"""
import re
import sys
from pathlib import Path

d, n = Path(sys.argv[1]), sys.argv[2]
script = (d / f"ep{n}-script.md").read_text(encoding="utf-8").split("---", 2)[2]
# 2026-11-23 から2人（堀田・横井。NotebookLM の音声の2人に合わせる）。それより前の回は3人（司あり）
SPEAKERS = ("堀田", "横井", "司") if re.search(r"^司:", script, re.M) else ("堀田", "横井")
facts = (d / f"ep{n}-facts.md").read_text(encoding="utf-8")
lines = [ln for ln in script.splitlines() if re.match(r"^(堀田|横井|司):", ln)]
bad = [ln for ln in script.splitlines() if ln.strip() and not ln.startswith("## ") and not re.match(r"^(堀田|横井|司):", ln)]


def spoken(ln):
    return re.sub(r"\{([^|}]*)\|([^}]*)\}", r"\2", ln.split(":", 1)[1])


def plain(t):
    return re.sub(r"\{([^|}]*)\|([^}]*)\}", r"\1", t)


tot = sum(len(spoken(ln)) for ln in lines)
print(f"spoken chars: {tot}  (~{tot / 300:.1f} min, guide ~6000 / 20 min; may run over (nobody stops teru) or stop early at a good break)")
print("share %:", {s: round(sum(len(spoken(ln)) for ln in lines if ln.startswith(s + ":")) / tot * 100) for s in SPEAKERS},
      "(target 堀田 45-50 / 横井 25-30 / 司 20-25)" if len(SPEAKERS) == 3 else "(target 堀田 55-65 / 横井 35-45)")
run = mx = 1
for a, b in zip(lines, lines[1:]):
    run = run + 1 if a.split(":")[0] == b.split(":")[0] else 1
    mx = max(mx, run)
print("max consecutive lines by one speaker:", mx, "(must be <= 2)")
long_lines = [spoken(ln)[:30] for ln in lines if len(spoken(ln)) > 200]
print("lines over 200 chars:", len(long_lines), long_lines)
print("lines without a speaker label:", len(bad), [b[:30] for b in bad])
wata = [ln for ln in lines if ln.startswith("司:")]
print("wata first-person (should be ~0):", sum(ln.count("俺") for ln in wata),
      "| rough endings (だな/だ。/ダメ):", sum(bool(re.search(r"だな|だ。|ダメ|じゃないですか", ln)) for ln in wata))
nums = lambda s: set(re.findall(r"\d+(?:\.\d+)?", s))
for name, text in (("script", plain(script)), ("article", plain((d / f"ep{n}-article.md").read_text(encoding="utf-8"))
                                                         if (d / f"ep{n}-article.md").exists() else "")):
    print(f"{name}: numbers not in facts:", sorted(nums(text) - nums(facts), key=float))

# ==== 2026-11-29 追加: 事実カードの「出どころ」と「規定の種別」の確認 ====
# きっかけ: 第5回で、別々の試験の休薬・中止基準を1つの表に混ぜてしまった（本人の指摘で判明）。
# 決まり: 数値を書くカードの行には、出どころ〔資料名〕と、規定の種別タグを付ける。
#   [添文] 電子添文が決めていること／[試験] 臨床試験のプロトコールの規定／[Q&A] 適正使用ガイドの Q&A が紹介しているもの／
#   [総説] 総説・論文／[審査] 審査報告書・再審査報告書
# とくに「休薬・中止・禁忌・再投与・日数・頻度」は、実務の判断に直結し、資料ごとに食い違いやすい。
RULE_WORDS = r"休薬|中止|禁忌|再投与|投与しない|投与可能|スキップ|延期"
TAGS = ("[添文]", "[試験]", "[Q&A]", "[総説]", "[審査]")

def indent(ln):
    return len(ln) - len(ln.lstrip())


# 子の箇条書きは、直前の浅い行（親）の出どころ・タグを引き継ぐものとして数える
fact_lines, carried = [], []
stack = []   # [(indent, has_src, has_tag)]
for ln in facts.splitlines():
    if not ln.strip().startswith(("-", "|", "*")):
        if ln.strip().startswith("#"):
            stack = []
        continue
    i = indent(ln)
    while stack and stack[-1][0] >= i:
        stack.pop()
    has_src = ("〔" in ln) or any(s for _, s, _ in stack if s)
    has_tag = any(g in ln for g in TAGS) or any(g for _, _, g in stack if g)
    stack.append((i, ("〔" in ln), any(g in ln for g in TAGS)))
    fact_lines.append(ln)
    carried.append((ln, has_src, has_tag))

rule_lines = [ln for ln in fact_lines if re.search(RULE_WORDS, ln)]
no_src = [ln for ln, s, _ in carried if re.search(RULE_WORDS, ln) and not s]
no_tag = [ln for ln, _, g in carried if re.search(RULE_WORDS, ln) and not g]
print(f"facts: rule lines (休薬/中止/…): {len(rule_lines)}"
      f" | without a source 〔…〕: {len(no_src)} | without a kind tag {'/'.join(TAGS)}: {len(no_tag)}")
for ln in no_src[:3]:
    print("   no source:", re.sub(r"\s+", " ", ln.strip())[:90])
for ln in no_tag[:3]:
    print("   no tag   :", re.sub(r"\s+", " ", ln.strip())[:90])

# 同じ数値に別の種別タグが付いていたら「合成」の疑いとして出す（第5回の蛋白尿で起きたこと）
by_num = {}
for ln in rule_lines:
    for g in TAGS:
        if g in ln:
            for v in re.findall(r"\d+(?:\.\d+)?", ln):
                by_num.setdefault(v, set()).add(g)
mixed = {v: sorted(gs) for v, gs in by_num.items() if len(gs) > 1}
print("facts: same number under different kinds (check you are not merging documents):",
      dict(sorted(mixed.items(), key=lambda kv: float(kv[0]))[:6]) or "none")

# 台本・記事で「休薬・中止」を語っている行数（目視の目印。カード側の行数と釣り合うか）
for name, text in (("script", plain(script)),
                   ("article", plain((d / f"ep{n}-article.md").read_text(encoding="utf-8"))
                    if (d / f"ep{n}-article.md").exists() else "")):
    hits = [ln for ln in text.splitlines() if re.search(RULE_WORDS, ln)]
    print(f"{name}: lines about 休薬/中止: {len(hits)} (each must trace to a tagged facts line)")
