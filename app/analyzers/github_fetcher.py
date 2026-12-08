"""Public GitHub file and repository fetcher for multi-file code auditing."""

from __future__ import annotations

from urllib.parse import urlparse
import httpx


_SUPPORTED_EXTS = (".py", ".js", ".ts", ".jsx", ".tsx", ".java", ".go", ".cpp", ".c")


def parse_github_url(url: str) -> dict[str, str]:
    """Parse a public GitHub blob or repo URL into owner, repo, branch, and path."""
    cleaned = url.strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme != "https":
        raise ValueError("URL must use https://.")
    if parsed.netloc.lower() not in {"github.com", "www.github.com", "raw.githubusercontent.com"}:
        raise ValueError("URL must be a public github.com or raw.githubusercontent.com link.")

    parts = [p for p in parsed.path.split("/") if p]
    if parsed.netloc.lower() == "raw.githubusercontent.com":
        if len(parts) < 4:
            raise ValueError("Invalid raw.githubusercontent.com URL.")
        return {
            "kind": "raw",
            "owner": parts[0],
            "repo": parts[1],
            "branch": parts[2],
            "path": "/".join(parts[3:]),
            "raw_url": cleaned,
        }

    if len(parts) < 2:
        raise ValueError("GitHub URL must include owner and repository name.")

    owner, repo = parts[0], parts[1].removesuffix(".git")
    if len(parts) >= 5 and parts[2] == "blob":
        branch = parts[3]
        file_path = "/".join(parts[4:])
        return {
            "kind": "file",
            "owner": owner,
            "repo": repo,
            "branch": branch,
            "path": file_path,
            "raw_url": f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{file_path}",
        }

    return {"kind": "repo", "owner": owner, "repo": repo, "branch": "", "path": ""}


async def fetch_github_target(url: str, max_files: int = 5) -> dict[str, object]:
    """Fetch either a single GitHub file or top source files from a public GitHub repository."""
    info = parse_github_url(url)
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "CodePulse-AI-Auditor"}

    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
        if info["kind"] in {"file", "raw"}:
            resp = await client.get(info["raw_url"], headers=headers)
            resp.raise_for_status()
            return {
                "kind": "file",
                "repo": f"{info['owner']}/{info['repo']}",
                "files": [{"path": info["path"], "content": resp.text[:40000]}],
            }

        owner, repo = info["owner"], info["repo"]
        repo_meta = await client.get(f"https://api.github.com/repos/{owner}/{repo}", headers=headers)
        repo_meta.raise_for_status()
        default_branch = repo_meta.json().get("default_branch", "main")

        tree_resp = await client.get(
            f"https://api.github.com/repos/{owner}/{repo}/git/trees/{default_branch}?recursive=1",
            headers=headers,
        )
        tree_resp.raise_for_status()
        tree = tree_resp.json().get("tree", [])

        candidates = [
            item["path"]
            for item in tree
            if item.get("type") == "blob"
            and item.get("path", "").lower().endswith(_SUPPORTED_EXTS)
            and not any(skip in item["path"].lower() for skip in ("node_modules/", ".venv/", "dist/", "build/", "test_"))
            and (item.get("size") or 0) <= 60000
        ][:max_files]

        if not candidates:
            raise ValueError("No supported source files found in this public repository.")

        files: list[dict[str, str]] = []
        for path in candidates:
            raw_url = f"https://raw.githubusercontent.com/{owner}/{repo}/{default_branch}/{path}"
            file_resp = await client.get(raw_url, headers=headers)
            if file_resp.status_code == 200:
                files.append({"path": path, "content": file_resp.text[:30000]})

        return {
            "kind": "repo",
            "repo": f"{owner}/{repo}",
            "branch": default_branch,
            "files": files,
        }
