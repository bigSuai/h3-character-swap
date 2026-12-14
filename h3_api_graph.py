from typing import Any
import math

def align_frames(frames: int) -> int:
    """Match nodes_minimax_h3.temporal_shape: upward to 17*k + 5."""
    if isinstance(frames, bool) or not isinstance(frames, int) or not 5 <= frames <= 3600:
        raise ValueError("frames must be an integer between 5 and 3600")
    aligned = frames + (5 - frames % 17) % 17
    if aligned > 3600:
        raise ValueError("aligned frame count exceeds the node's 3600-frame limit")
    return aligned


def _is_link(value: Any) -> bool:
    return (isinstance(value, list) and len(value) == 2
            and isinstance(value[0], str) and type(value[1]) is int)


def _spec(spec: Any) -> tuple[Any, dict[str, Any]]:
    if not isinstance(spec, (list, tuple)) or not spec:
        raise ValueError(f"invalid object-info input specification: {spec!r}")
    return spec[0], spec[1] if len(spec) > 1 and isinstance(spec[1], dict) else {}


def _expanded_inputs(
    groups: dict[str, Any], values: dict[str, Any], prefix: str = ""
) -> tuple[dict[str, Any], set[str]]:
    """Expand only selected V3 DynamicCombo branches, as ComfyUI does."""
    declared: dict[str, Any] = {}
    required: set[str] = set()
    for group in ("required", "optional"):
        for name, spec in groups.get(group, {}).items():
            path = f"{prefix}.{name}" if prefix else name
            declared[path] = spec
            if group == "required":
                required.add(path)
            kind, options = _spec(spec)
            if kind == "COMFY_AUTOGROW_V3":
                template = options["template"]
                child = next(iter(template["input"].get("required", {}).values()), None)
                if child is None:
                    child = next(iter(template["input"].get("optional", {}).values()))
                names = template.get("names") or [f"{template['prefix']}{i}" for i in range(template["max"])]
                for index, child_name in enumerate(names):
                    child_path = f"{path}.{child_name}"
                    declared[child_path] = child
                    if index < template.get("min", 0):
                        required.add(child_path)
            if kind == "COMFY_DYNAMICCOMBO_V3" and path in values:
                branch = next((option for option in options.get("options", [])
                               if option.get("key") == values[path]), None)
                if branch is not None:
                    nested, nested_required = _expanded_inputs(
                        branch.get("inputs", {}), values, path)
                    declared.update(nested)
                    required.update(nested_required)
    return declared, required


def validate_graph(graph: dict[str, Any], object_info: dict[str, Any]) -> None:
    """Fail closed for missing nodes/fields/files, enums, invalid links or cycles.

    This is schema validation against a supplied snapshot, not proof that a
    model loads or that a render succeeds. No execution or remote calls occur.
    """
    if not isinstance(object_info, dict) or not object_info:
        raise ValueError("object-info must be the nonempty JSON object from /object_info")
    errors: list[str] = []
    dependencies: dict[str, set[str]] = {node_id: set() for node_id in graph}
    for node_id, node in graph.items():
        class_type = node["class_type"]
        schema = object_info.get(class_type)
        if not isinstance(schema, dict):
            errors.append(f"{node_id}: missing node class {class_type}")
            continue
        values = node["inputs"]
        declared, required = _expanded_inputs(schema.get("input", {}), values)
        for missing in sorted(required - values.keys()):
            errors.append(f"{node_id} {class_type}: missing required input {missing}")
        for field, value in values.items():
            label = f"{node_id} {class_type}.{field}"
            # Frontend 1.49 serializes LoadVideo's canvas-only preview widget.
            # ComfyUI validates/executes only declared inputs; this is UI metadata.
            if class_type == "LoadVideo" and field == "video-preview":
                continue
            if field not in declared:
                errors.append(f"{label}: input is not declared by this installation")
                continue
            kind, options = _spec(declared[field])
            if _is_link(value):
                upstream, slot = value
                if upstream not in graph:
                    errors.append(f"{label}: missing upstream node {upstream}")
                    continue
                dependencies[node_id].add(upstream)
                upstream_schema = object_info.get(graph[upstream]["class_type"], {})
                outputs = upstream_schema.get("output", [])
                if not 0 <= slot < len(outputs):
                    errors.append(f"{label}: invalid upstream output index {slot}")
                elif isinstance(kind, str) and kind not in ("*", outputs[slot]):
                    allowed = set(kind.split(","))
                    if outputs[slot] != "*" and outputs[slot] not in allowed:
                        errors.append(f"{label}: {outputs[slot]} output cannot feed {kind}")
                continue

            choices = None
            if isinstance(kind, list):
                choices = kind
            elif kind == "COMBO":
                choices = options.get("options")
            elif kind == "COMFY_DYNAMICCOMBO_V3":
                choices = [item["key"] for item in options.get("options", [])]
            if choices is not None:
                if value not in choices:
                    errors.append(f"{label}: {value!r} is not available; options={choices[:8]!r}")
                continue
            if kind in ("INT", "FLOAT"):
                valid = (type(value) is int if kind == "INT"
                         else type(value) in (int, float) and math.isfinite(value))
                if not valid:
                    errors.append(f"{label}: expected {kind}")
                elif (("min" in options and value < options["min"])
                      or ("max" in options and value > options["max"])):
                    errors.append(f"{label}: value is outside the schema bounds")
            elif kind == "STRING" and not isinstance(value, str):
                errors.append(f"{label}: expected STRING")
            elif kind == "BOOLEAN" and type(value) is not bool:
                errors.append(f"{label}: expected BOOLEAN")
            elif kind not in ("STRING", "BOOLEAN"):
                errors.append(f"{label}: {kind} requires a link, not a literal")

    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(node_id: str) -> None:
        if node_id in visiting:
            raise ValueError(f"cycle in graph at node {node_id}")
        if node_id in visited:
            return
        visiting.add(node_id)
        for upstream in dependencies[node_id]:
            visit(upstream)
        visiting.remove(node_id)
        visited.add(node_id)

    for node_id in graph:
        visit(node_id)
    if errors:
        raise ValueError("object-info validation failed:\n  " + "\n  ".join(errors))


