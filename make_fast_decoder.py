"""Select the five-step cosine grid from the exported ten-step Euler solver."""
from pathlib import Path
import re

import numpy as np
import onnx
from onnx import numpy_helper

model_dir = Path(__file__).resolve().parent / "model"
model = onnx.load(model_dir / "conditional_decoder.onnx", load_external_data=False)
graph = model.graph
nodes = list(graph.node)
by_output = {value: node for node in nodes for value in node.output}
params = {item.name: item for item in graph.initializer}

# Locate the unrolled Euler updates from x <- x + dt * (1.7*velocity - 0.7*unconditioned_velocity).
state = "/Mul_5_output_0"
steps = []
for node in nodes:
    if node.op_type != "Add" or node.input[0] != state or not re.fullmatch(r"/Add_\d+", node.name):
        continue
    increment = by_output.get(node.input[1])
    if increment is None or increment.op_type != "Mul" or increment.input[0] not in params:
        continue
    delta = numpy_helper.to_array(params[increment.input[0]])
    if delta.shape != (1,) or not 0 < delta[0] < 1:
        continue
    state = node.output[0]
    steps.append((node, increment, float(delta[0])))
assert len(steps) == 10 and abs(sum(dt for _, _, dt in steps) - 1) < 1e-5
assert steps[-1][0].output[0] == "/Cast_464_output_0"

aliases = {}
for index in range(0, len(steps), 2):
    _, advance, dt = steps[index]
    skipped, _, next_dt = steps[index+1]
    advance_name = "five_step_delta_" + str(index // 2)
    graph.initializer.append(numpy_helper.from_array(np.array([dt + next_dt], dtype=np.float32), advance_name))
    advance.input[0] = advance_name
    aliases[skipped.output[0]] = skipped.input[0]

def child_graphs(node):
    for attr in node.attribute:
        if attr.type == onnx.AttributeProto.GRAPH:
            yield attr.g
        elif attr.type == onnx.AttributeProto.GRAPHS:
            yield from attr.graphs


def fix_inputs(nodes):
    used = set()
    for node in nodes:
        for index, name in enumerate(node.input):
            node.input[index] = aliases.get(name, name)
        used.update(node.input)
        for child in child_graphs(node):
            used.update(fix_inputs(child.node))
            used.update(item.name for item in child.output)
    return used

reachable = {item.name for item in graph.output}
retained = []
for node in reversed(nodes):
    if reachable.intersection(node.output):
        retained.append(node)
        reachable.update(fix_inputs([node]))
del graph.node[:]
graph.node.extend(reversed(retained))
initializers = [item for item in graph.initializer if item.name in reachable]
del graph.initializer[:]
graph.initializer.extend(initializers)
onnx.save(model, model_dir / "conditional_decoder_fast.onnx")
print("Retained", len(retained), "of", len(nodes), "nodes. Flow steps: five.")
