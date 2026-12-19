import unittest
from experiments.handoff_budget import Contact, replay, p95
from experiments.matched_load import simulate, threshold


class MatchedLoadTests(unittest.TestCase):
    def test_hand_computed_fifo(self):
        # Every lookup, including a subsequent denial, consumes a slot.
        rows = [Contact(0, 9, 1, "resume"), Contact(0, 4, 1, "denied"),
                Contact(0, 9, 1, "resume"), Contact(20, 9, 1, "resume")]
        self.assertEqual(simulate(rows, 0, 5), [6, 18, 6])
        self.assertEqual(simulate(rows, 1, 5), [6, 16, 6])
        self.assertEqual(simulate(rows, 2, 5), [6, 11, 6])
        self.assertEqual(simulate(rows, 4, 5), [6, 8, 6])

    def test_no_overhead(self):
        rows = [Contact(i, 5, 2, "resume") for i in range(65)]
        for n in (0, 1, 2, 4, 8):
            self.assertEqual(simulate(rows, n, 0), replay(rows, "blocking"))
        self.assertEqual(threshold(rows, p95(replay(rows, "fresh"))), 3)

    def test_first_threshold_and_saturated_queue(self):
        rows = [Contact(0, 8, 3, "resume") for _ in range(250)]
        target = p95(replay(rows, "fresh"))
        limit = threshold(rows, target)
        self.assertLess(p95(simulate(rows, 0, limit - 1)), target)
        self.assertGreaterEqual(p95(simulate(rows, 0, limit)), target)
        self.assertEqual(limit, 5)
        self.assertEqual(threshold(rows, 1), 0)

    def test_larger_pool_cannot_add_waiting(self):
        rows = [Contact(i // 3, 5, i % 3, "resume") for i in range(35)]
        last = simulate(rows, 0, 11)
        for n in (1, 2, 4, 8):
            current = simulate(rows, n, 11)
            self.assertTrue(all(a <= b for a, b in zip(current, last)))
            last = current


if __name__ == "__main__":
    unittest.main()
