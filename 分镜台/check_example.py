"""Exercise the public sample in an isolated local workspace without a video API."""
import tempfile
from pathlib import Path
from unittest.mock import patch
import board
import workspace
import harness
import routing

def main():
    story = board.read(board.ROOT / 'examples' / '首稿一镜.json')
    with tempfile.TemporaryDirectory(dir=board.ROOT / 'projects') as folder:
        projects = Path(folder) / 'projects'
        with patch.object(board, 'PROJECTS', projects), patch.object(workspace, 'PROJECTS', projects):
            assert harness.studio_list()['projects'] == []
            state = harness.studio_create('demo', title=story['title'], idea=story['idea'])
            args = dict(project='demo', version=state['version'], story=story)
            report = harness.studio_preview(**args)
            plan = report['generation'][0]['plan']
            assert plan['mode'] == 'reference' and plan['count'] == 5
            assert len(plan['issues']) == 3  # Missing reference art is reported before approval.
            assert routing.roles({'inputPlan': plan}) == ['reference_image'] * 5
            assert routing.roles({'inputPlan': {'mode': 'frames'}}) == ['first_frame', 'last_frame']
            assert harness.studio_propose(**args, label='首次送审')['humanReview']
            assert harness.studio_status('demo')['version'] == state['version']
            print("OK: empty workspace, shot planning, input validation and human review")
if __name__ == '__main__':
    main()
