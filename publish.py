"""First publish only. Run beside the extracted TradeLens directory."""

from pathlib import Path
import subprocess, sys, os, shutil, hashlib, json

BASE = Path(__file__).resolve().parent
ROOT = BASE / "TradeLens"
OWNER = "jiaozi-creator"
REPO = OWNER + "/TradeLens"
HOME = "https://jiaozi-creator.github.io/TradeLens/"


def run(*args, read=False, body=None):
    result = subprocess.run(
        args,
        cwd=ROOT,
        text=True,
        input=body,
        encoding="utf-8",
        stdout=subprocess.PIPE if read else None,
        check=True,
    )
    return result.stdout.strip() if read else ""


def check_files():
    data = json.loads((BASE / "manifest.json").read_text("utf8"))
    for f, digest in data.items():
        p = ROOT / f
        if (
            p.is_symlink()
            or not p.resolve().is_relative_to(ROOT)
            or not p.is_file()
            or hashlib.sha256(p.read_bytes()).hexdigest() != digest
        ):
            raise SystemExit("文件缺失或已修改，请在全新解压的目录发布。" + f)
    return sorted(data)


def main():
    files = check_files()
    if "--check" in sys.argv:
        print("本地校验通过，清单文件数", len(files))
        return
    if not all(shutil.which(t) for t in ["git", "gh"]):
        raise SystemExit("请安装 Git 和 GitHub CLI，重新打开终端后再运行。")
    if (ROOT / ".git").exists():
        raise SystemExit("已存在本地 Git 历史，为避免重复提交已停止。请查看发布说明。")
    if subprocess.run(
        ["gh", "auth", "status", "--hostname", "github.com"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ).returncode:
        run(
            "gh",
            "auth",
            "login",
            "--hostname",
            "github.com",
            "--git-protocol",
            "https",
            "--web",
            "--scopes",
            "workflow",
        )
    account = run(
        "gh", "api", "--hostname", "github.com", "user", "--jq", ".login", read=True
    )
    if account.lower() != OWNER.lower():
        raise SystemExit("账号不匹配，当前为 " + account + "，请切换到 " + OWNER)
    print("将以 " + account + " 身份创建公开仓库 " + REPO + " 并发布公开的静态演示。")
    print(
        "仅提交清单中的 "
        + str(len(files))
        + " 个文件。可在 manifest.json 中查看完整列表。"
    )
    if input("输入 PUBLISH 确认公开发布，其余输入退出 > ").strip() != "PUBLISH":
        return
    if (
        subprocess.run(
            ["gh", "repo", "view", "github.com/" + REPO],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode
        == 0
    ):
        raise SystemExit("仓库已存在，未修改远程仓库。")
    uid = run("gh", "api", "--hostname", "github.com", "user", "--jq", ".id", read=True)
    run("git", "init", "-b", "main")
    run("git", "config", "--local", "user.name", account)
    run(
        "git",
        "config",
        "--local",
        "user.email",
        uid + "+" + account + "@users.noreply.github.com",
    )
    run("git", "add", "--", *files)
    if sorted(run("git", "ls-files", read=True).splitlines()) != files:
        raise SystemExit("暂存文件与清单不一致，请检查 Git 忽略规则。")
    run(
        "git",
        "commit",
        "-m",
        "Release TradeLens 2.0: evidence review, archive search and public demo",
    )
    run(
        "gh",
        "repo",
        "create",
        REPO,
        "--public",
        "--source=.",
        "--remote=origin",
        "--homepage",
        HOME,
        "--description",
        "Evidence-based market research with source tracing, conflict review and local full-text search.",
    )
    run("git", "remote", "set-url", "origin", "https://github.com/" + REPO + ".git")
    run(
        "git",
        "-c",
        "credential.helper=",
        "-c",
        "credential.helper=!gh auth git-credential",
        "push",
        "-u",
        "origin",
        "main",
    )
    print("源码已上传 https://github.com/" + REPO)
    body = json.dumps({"source": {"branch": "main", "path": "/docs"}})
    try:
        run(
            "gh",
            "api",
            "--hostname",
            "github.com",
            "--method",
            "POST",
            "repos/" + REPO + "/pages",
            "--input",
            "-",
            body=body,
            read=True,
        )
        print("已请求部署，等待 GitHub Pages 构建完成后访问 " + HOME)
    except subprocess.CalledProcessError:
        print(
            "请在仓库 Settings → Pages 选择 Deploy from a branch → main → /docs，保存。"
        )


if __name__ == "__main__":
    os.environ["GH_HOST"] = "github.com"
    try:
        main()
    except subprocess.CalledProcessError:
        sys.exit("操作中断，请检查上方提示与发布说明。脚本不会强制推送或删除远程仓库。")
