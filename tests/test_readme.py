"""Every example the README shows runs, in order, and gives what the comment beside it says."""
import ast
import re
from pathlib import Path

README = (Path(__file__).resolve().parents[1] / "README.md").read_text()


def test_the_readme_s_examples_give_what_they_say():
    names, checked = {"print": lambda *_: None}, 0
    for block in re.findall(r"```python\n(.*?)```", README, re.S):
        lines = block.splitlines()
        for node in ast.parse(block).body:
            code = ast.get_source_segment(block, node)
            says = re.search(r"#\s+(.+)$", lines[node.end_lineno - 1][node.end_col_offset:])
            if isinstance(node, ast.Expr) and says:
                try:
                    expected = ast.literal_eval(says.group(1))
                except (ValueError, SyntaxError):
                    expected = None
                if expected is not None:
                    assert eval(code, names) == expected, code
                    checked += 1
                    continue
            exec(compile(ast.Module([node], []), "README.md", "exec"), names)
    assert checked >= 5
