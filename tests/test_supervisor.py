import tempfile
import time
import unittest
from pathlib import Path

from core.supervisor import AgentSupervisor


class SupervisorTests(unittest.TestCase):
    def test_independent_operation_is_observable(self):
        with tempfile.TemporaryDirectory() as directory:
            supervisor = AgentSupervisor(Path(directory), max_workers=1)
            try:
                task = supervisor.submit("analysis", lambda path: path.name)
                for _ in range(20):
                    if supervisor.status(task.id).status == "completed":
                        break
                    time.sleep(0.01)
                self.assertEqual(supervisor.status(task.id).result, Path(directory).name)
            finally:
                supervisor.shutdown()


if __name__ == "__main__":
    unittest.main()
