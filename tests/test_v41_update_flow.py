"""4.1 beta.5: web update state chain in v41-app.yaml.

Regression: a later edit put `live.integration = ...` between the `via_ha`
branch and `else if (... bridge_failed ...)`, which broke the S3 build
("expected '}' before 'else'"). The state chain must stay one if/else chain.
"""
import pathlib
import re
import unittest

APP = pathlib.Path(__file__).resolve().parents[1] / "esphome" / "v41-app.yaml"


class UpdateStateChain(unittest.TestCase):
    def test_chain_is_contiguous(self):
        lines = APP.read_text().splitlines()
        start = next(i for i, l in enumerate(lines) if 'live.update_state = "bridge";' in l)
        chain = []
        for line in lines[start:start + 8]:
            chain.append(line.strip())
            if "bridge_failed" in line:
                break
        self.assertIn('live.update_state = "via_ha";', chain)
        self.assertTrue(chain[-1].startswith("else if (id(pw_update_bridge_failed)"), chain)
        # Only the chain itself: if/else branches and their wrapped condition.
        for line in chain[1:]:
            self.assertTrue(re.match(r"(else|static_cast|live\.update_state)", line), line)

    def test_no_dangling_else_after_statement(self):
        # An `else` may only follow an if-branch, never a plain assignment to
        # an unrelated live field.
        lines = [l.strip() for l in APP.read_text().splitlines()]
        for prev, line in zip(lines, lines[1:]):
            if line.startswith("else") and prev.startswith("live.") and "update_state" not in prev:
                self.fail(f"dangling else after: {prev}")


if __name__ == "__main__":
    unittest.main()
