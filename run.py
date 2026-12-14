import argparse
import json
import time
import uuid
from pathlib import Path

import requests

from h3_reference_graph import build_reference_graph, validate_graph

BASE = "http://127.0.0.1:18188"
session = requests.Session()
session.trust_env = False


def api(path, **kwargs):
    method = "POST" if "files" in kwargs or "json" in kwargs else "GET"
    response = session.request(method, BASE + path, timeout=180,
                               allow_redirects=False, **kwargs)
    if response.status_code != 200:
        raise RuntimeError(f"{path}: HTTP {response.status_code} {response.text[:300]}")
    return response


def idle():
    queue = api("/queue").json()
    if queue["queue_running"] or queue["queue_pending"]:
        raise RuntimeError("Shared queue busy. Wait and retry.")


def check_nodes(graph):
    available = api("/object_info").json()
    missing = {node["class_type"] for node in graph.values()} - set(available)
    if missing:
        raise RuntimeError("Missing nodes: " + ", ".join(sorted(missing)))


def submit(config, folder):
    graph, _ = build_reference_graph(config)
    uid = uuid.uuid4().hex
    config["name"] = config["name"][:45] + "_" + uid
    inputs = []
    for kind in ("images", "videos", "audios"):
        for item in config.get(kind, []):
            path = (folder / item["file"]).resolve()
            if not path.is_relative_to(folder.resolve()) or not path.is_file():
                raise ValueError(item["file"])
            if path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".mp4", ".wav"):
                raise ValueError(path.name)
            inputs.append((item, path))
    idle()
    check_nodes(graph)
    for i, (item, path) in enumerate(inputs):
        name = f"{uid}_{i}{path.suffix.lower()}"
        with path.open("rb") as stream:
            result = api("/upload/image", files={"image": (name, stream)}).json()
        if result["name"] != name or result.get("subfolder"):
            raise RuntimeError("Unexpected upload destination")
        item["file"] = name
    graph, _ = build_reference_graph(config)
    validate_graph(graph, api("/object_info").json())
    idle()
    print("Submitting", uid, flush=True)
    return api("/prompt", json={"prompt": graph, "client_id": uid}).json()["prompt_id"]


def fetch(job):
    job = str(uuid.UUID(job))
    if Path(job + ".mp4").exists():
        raise FileExistsError(job + ".mp4")
    print("Resume: python run.py --resume", job, flush=True)
    for _ in range(1440):
        record = api("/history/" + job).json().get(job)
        if not record:
            time.sleep(5)
            continue
        if record.get("status", {}).get("status_str") == "error":
            raise RuntimeError("Generation failed. Check server logs.")
        for entries in record.get("outputs", {}).get("92", {}).values():
            if not isinstance(entries, list):
                continue
            for entry in entries:
                if not isinstance(entry, dict) or not entry.get("filename", "").lower().endswith(".mp4"):
                    continue
                params = dict(filename=entry["filename"], type="output", subfolder=entry.get("subfolder", ""))
                data = api("/view", params=params).content
                if data[4:8] != b"ftyp":
                    raise RuntimeError("Invalid MP4 header")
                with open(job + ".mp4", "xb") as out:
                    out.write(data)
                print(job + ".mp4")
                return
        raise RuntimeError("No MP4 in SaveVideo output")
    raise TimeoutError("Check server history before resuming")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("config", type=Path, nargs="?")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--submit", action="store_true")
    mode.add_argument("--resume")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.resume:
        fetch(args.resume)
    elif args.check:
        idle()
        template = Path(__file__).with_name("scene.json")
        check_nodes(build_reference_graph(json.loads(template.read_text(encoding="utf8")))[0])
        print("Queue empty. Required node classes available.")
    elif args.config:
        cfg = json.loads(args.config.read_text(encoding="utf-8-sig"))
        if args.submit:
            fetch(submit(cfg, args.config.parent))
        else:
            graph, bindings = build_reference_graph(cfg)
            print(graph["104"]["inputs"]["length"], "frames", bindings)
    else:
        parser.print_help()
