"""Render human-edited interface copy into two standalone static pages."""
from html import escape
from html.parser import HTMLParser
from pathlib import Path
import re

COPY = {}
for line in Path(__file__).with_name("overview_copy.txt").read_text().splitlines():
    if line.strip():
        source, plain, english = line.split("|")
        COPY[source] = (plain or source, english)

DYNAMIC = [
    (r"退出 (\d+) / stdout (\d+) B", "退出码 {0} / 输出 {1} 字节", "Exit {0} / output {1} bytes"),
    (r"断电 ≥ (\d+) s", "模拟断电至少 {0} 秒", "Power off for ≥ {0} s"),
    (r"图案为 SHA-256 摘要位图 · 副本翻转字节偏移 (\d+) 的一位", "图案为 SHA-256 摘要位图。副本只改了一个位，字节偏移为 {0}。", "The pattern shows a SHA-256 fingerprint. One bit was flipped at byte offset {0}."),
    (r"(原规则|候选规则)，高奖励侧占时 ([0-9.]+%)", "{0}，在食物较多的一边度过 {1} 的时间", "{0}, {1} of the time on the higher-food side"),
]


def copy(text, en):
    if text in COPY:
        return COPY[text][en]
    for pattern, zh, english in DYNAMIC:
        match = re.fullmatch(pattern, text)
        if match:
            args = [COPY.get(v, (v, v))[en] for v in match.groups()]
            return (english if en else zh).format(*args)
    if " · " in text and re.search(r"[\u4e00-\u9fff]", text):
        return " · ".join(copy(word, en) for word in text.split(" · "))
    if re.search(r"[\u4e00-\u9fff]", text):
        raise ValueError(f"Missing interface translation: {text}")
    return text.replace("（", " (").replace("）", ")") if en else text


class Page(HTMLParser):
    def __init__(self, en):
        super().__init__(convert_charrefs=False)
        self.en = en
        self.parts = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        switch = values.get("class") == "language-switch"
        rendered = []
        for key, value in attrs:
            if value is None:
                rendered.append(" " + key)
                continue
            if key in ("alt", "title", "aria-label") or (key=="content" and values.get("name")=="description"):
                value = copy(value, self.en)
            if self.en and tag=="html" and key=="lang":
                value = "en"
            if self.en and key == "href" and value in ("./robot/", "./robot/room/", "./robot/town/"):
                value += "?lang=en"
            if self.en and switch:
                if key=="href": value = "./index.html"
                if key in ("hreflang","lang"): value = "zh-CN"
            rendered.append(f' {key}="{escape(value, quote=True)}"')
        self.parts.append("<" + tag + "".join(rendered) + ">")

    def handle_data(self, text):
        if not text.strip():
            self.parts.append(text)
            return
        first = len(text) - len(text.lstrip())
        last = len(text.rstrip())
        core = text[first:last]
        translated = "中文" if self.en and core=="English" else copy(core, self.en)
        self.parts.append(text[:first]+escape(translated, quote=False)+text[last:])

    def handle_endtag(self, tag): self.parts.append(f"</{tag}>")
    def handle_decl(self, decl): self.parts.append(f"<!{decl}>")
    def handle_comment(self, data): self.parts.append(f"<!--{data}-->")
    def handle_entityref(self, name): self.parts.append(f"&{name};")
    def handle_charref(self, name): self.parts.append(f"&#{name};")


def localized(page, en):
    parser = Page(en)
    parser.feed(page)
    parser.close()
    result = "".join(parser.parts)
    if en:
        result = result.replace(".<a ", ". <a ")
        result = re.sub(r"(?<=\w)<strong>", " <strong>", result)
        result = re.sub(r"</strong>(?=[A-Za-z])", "</strong> ", result)
    return result
