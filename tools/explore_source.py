"""Temporary: does a model file from Hugging Face work in Ollama like Ollama's own copy?"""
import hashlib, json, sys, urllib.request

URL = "http://127.0.0.1:11434"
which, WANT = sys.argv[1], {
    "gemma": [("google/gemma-4-E4B-it-qat-q4_0-gguf", ["gemma-4-E4B_q4_0-it.gguf", "gemma-4-E4B-it-mmproj.gguf"])],
    "gemma-unsloth": [("unsloth/gemma-4-E4B-it-GGUF", ["gemma-4-E4B-it-Q4_K_M.gguf", "mmproj-F16.gguf"])],
    "qwen": [("ggml-org/Qwen3.5-4B-GGUF", ["Qwen3.5-4B-Q4_K_M.gguf", "mmproj-Qwen3.5-4B-Q8_0.gguf"])],
}
official = json.load(open("official.json"))
for repo, names in WANT[which]:
    info = json.load(urllib.request.urlopen(f"https://huggingface.co/api/models/{repo}?blobs=true"))
    print("REPO", repo, info["sha"], info.get("cardData", {}).get("license"))
    files = {}
    for s in info["siblings"]:
        if s["rfilename"] in names:
            print("FILE", s["rfilename"], s["size"], s["lfs"]["sha256"], flush=True)
            sha = hashlib.sha256()
            with urllib.request.urlopen(f"https://huggingface.co/{repo}/resolve/{info['sha']}/{s['rfilename']}") as r, open("part", "wb") as out:
                print("  served by", r.url.split("/")[2])
                while chunk := r.read(1 << 22):
                    sha.update(chunk); out.write(chunk)
            assert sha.hexdigest() == s["lfs"]["sha256"]
            with open("part", "rb") as f:
                req = urllib.request.Request(f"{URL}/api/blobs/sha256:{sha.hexdigest()}", f, {"Content-Length": str(s["size"])}, method="POST")
                print("  blob", urllib.request.urlopen(req).status, flush=True)
            files[s["rfilename"]] = "sha256:" + sha.hexdigest()
    body = {"model": "second", "files": files, **official}
    print("CREATE", json.dumps(body)[:600])
    for line in urllib.request.urlopen(urllib.request.Request(URL + "/api/create", json.dumps(body).encode())):
        print("  ", line.decode().strip()[:200], flush=True)
show = json.load(urllib.request.urlopen(urllib.request.Request(URL + "/api/show", b'{"model":"second"}')))
print("SHOW", {k: show.get(k) for k in ("details", "capabilities", "parameters", "renderer", "parser")})
print("TAGS", urllib.request.urlopen(URL + "/api/tags").read().decode()[:900])
