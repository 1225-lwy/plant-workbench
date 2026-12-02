# 环境里没有 PyYAML，这里写个够用的 YAML 子集解析器，专门用来校验 workflow 与 project.yml
# 的结构（缩进、键值、序列、块标量），发现自己写错缩进这类低级但致命的问题。
import sys


class YamlError(Exception):
    pass


def tokenize(text):
    tokens = []
    for lineno, raw in enumerate(text.splitlines(), 1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        leading = len(raw) - len(raw.lstrip(" "))
        if leading < len(raw) and raw[leading] == "\t":
            raise YamlError("line %d: 用 tab 缩进" % lineno)
        if "\t" in raw:
            raise YamlError("line %d: 含 tab 字符" % lineno)
        tokens.append([leading, raw[leading:].rstrip(), lineno])
    return tokens


def parse_block(tokens, index, min_indent):
    if index >= len(tokens):
        return None, index
    indent = tokens[index][0]
    if indent < min_indent:
        return None, index

    if tokens[index][1].startswith("- "):
        items = []
        while index < len(tokens):
            line_indent, content, lineno = tokens[index]
            if line_indent != indent or not content.startswith("- "):
                break
            rest = content[2:].strip()
            index += 1
            if not rest:
                value, index = parse_block(tokens, index, indent + 1)
                items.append(value)
            elif _looks_like_mapping(rest):
                # "- key: value" → 该序列项是一个映射，后续键在更深的缩进里
                tokens[index - 1] = [indent + 2, rest, lineno]
                value, index = parse_block(tokens, index - 1, indent + 2)
                items.append(value)
            else:
                items.append(rest)
        return items, index

    mapping = {}
    while index < len(tokens):
        line_indent, content, lineno = tokens[index]
        if line_indent < indent:
            break
        if line_indent > indent:
            raise YamlError("line %d: 缩进比同级更深（%d > %d）" % (lineno, line_indent, indent))
        if content.startswith("- "):
            break
        if _looks_like_mapping(content):
            key, _, rest = content.partition(":")
            key = key.strip()
            rest = rest.strip()
            index += 1
            if rest in ("|", ">", "|-", ">-", "|+", ">+"):
                blocks = []
                while index < len(tokens) and tokens[index][0] > indent:
                    blocks.append(tokens[index][1])
                    index += 1
                mapping[key] = "\n".join(blocks)
            elif rest == "":
                value, index = parse_block(tokens, index, indent + 1)
                mapping[key] = value
            else:
                mapping[key] = rest
        else:
            raise YamlError("line %d: 不是 key: value 形式: %r" % (lineno, content))
    return mapping, index


def _looks_like_mapping(content):
    if content.startswith(("'", '"')):
        return False
    if ":" not in content:
        return False
    key = content.split(":", 1)[0]
    if " " in key.strip():
        return False
    return True


def load(path):
    with open(path, "r", encoding="utf-8") as handle:
        text = handle.read()
    tokens = tokenize(text)
    if not tokens:
        raise YamlError("空文件")
    value, index = parse_block(tokens, 0, 0)
    if index != len(tokens):
        raise YamlError("line %d: 有多余内容无法归入结构" % tokens[index][2])
    return value


def check_workflow(data):
    problems = []
    if not isinstance(data, dict):
        return ["根节点不是映射"]
    for key in ("name", "on", "jobs"):
        if key not in data:
            problems.append("缺少顶层键 %s" % key)
    jobs = data.get("jobs") or {}
    if not isinstance(jobs, dict) or not jobs:
        problems.append("jobs 为空")
        return problems
    for job_name, job in jobs.items():
        if not isinstance(job, dict):
            problems.append("job %s 不是映射" % job_name)
            continue
        if "runs-on" not in job:
            problems.append("job %s 缺少 runs-on" % job_name)
        steps = job.get("steps")
        if not isinstance(steps, list) or not steps:
            problems.append("job %s 没有 steps" % job_name)
            continue
        for position, step in enumerate(steps, 1):
            if not isinstance(step, dict):
                problems.append("job %s 第 %d 个 step 不是映射" % (job_name, position))
                continue
            if "uses" not in step and "run" not in step:
                problems.append("job %s 第 %d 个 step 既没有 uses 也没有 run" % (job_name, position))
    return problems


def check_project_yml(data):
    problems = []
    if not isinstance(data, dict):
        return ["根节点不是映射"]
    if "name" not in data:
        problems.append("缺少 name")
    targets = data.get("targets")
    if not isinstance(targets, dict):
        problems.append("缺少 targets")
        return problems
    target = targets.get("PlantWorkbench")
    if not isinstance(target, dict):
        problems.append("targets 里没有 PlantWorkbench")
        return problems
    if target.get("type") != "application":
        problems.append("target 的 type 应为 application")
    sources = target.get("sources")
    if not isinstance(sources, list):
        problems.append("target 缺少 sources")
    settings = target.get("settings", {}).get("base", {})
    for key in ("PRODUCT_BUNDLE_IDENTIFIER", "INFOPLIST_FILE", "SWIFT_VERSION"):
        if key not in settings:
            problems.append("settings.base 缺少 %s" % key)
    return problems


def main():
    checks = [
        (r"D:\log\ios-pack\.github\workflows\build-ipa.yml", check_workflow),
        (r"D:\log\ios-pack\project.yml", check_project_yml),
    ]
    failed = False
    for path, checker in checks:
        try:
            data = load(path)
        except YamlError as exc:
            print("[FAIL] %s -> %s" % (path, exc))
            failed = True
            continue
        problems = checker(data)
        if problems:
            print("[FAIL] %s:" % path)
            for item in problems:
                print("   -", item)
            failed = True
        else:
            keys = list(data.keys()) if isinstance(data, dict) else type(data).__name__
            print("[ ok ] %s  顶层键: %s" % (path, keys))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
