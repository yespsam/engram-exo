import unittest

from tools.bigp3_backspace import replay


def run_keys(*keys):
    return replay([dict(id=k, coordinates=k, override=[]) for k in keys], 'id')


class StudyPBackspaceTests(unittest.TestCase):
    def test_only_first_attempt_at_restored_position_counts(self):
        run = run_keys('P', 'Z', 'Y', 'Bs', 'Bs', 'X', 'Bs', 'L')
        self.assertEqual(run['final_text'], 'pl')
        self.assertEqual(run['episodes'], [dict(position=2, target='l', wrong_trial=2,
                         first_key='Z', backspace_trial=5, next_trial=6, next_key='X',
                         outcome='not_corrected')])

    def test_requires_backspace_at_correct_position_and_a_next_selection(self):
        self.assertEqual(run_keys('M', 'P')['episodes'][0]['outcome'], 'no_return')
        self.assertEqual(run_keys('M', 'Bs')['episodes'][0]['outcome'], 'no_observed_next')
        self.assertEqual(run_keys('M', 'Bs', 'P')['episodes'][0]['outcome'], 'corrected')

    def test_ambiguous_command_censors_later_events(self):
        self.assertEqual(run_keys('M', 'Bs', 'F5', 'P')['episodes'][0]['outcome'], 'no_observed_next')
