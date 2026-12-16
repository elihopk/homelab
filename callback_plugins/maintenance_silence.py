# Lifts the Grafana maintenance silence however a playbook ends.
#
# maintenance-silence-start.yml silences Grafana at the start of deploy-homelab.yml,
# homelab-services.yml and update-services.yml, and maintenance-silence-end.yml lifts it at the
# end. Ansible skips that last play when the run dies first: every host of some play failed
# ("NO MORE HOSTS LEFT"), monitor itself failed, or someone pressed Ctrl-C. This plugin notes
# whether the start play ran and whether the end play finished; if a silence was started and not
# lifted, it runs maintenance-silence-end.yml once more as the process exits (atexit also runs
# after Ctrl-C). Only a hard kill (SIGKILL, power loss) skips it; then the silence still expires
# by itself after maintenance_silence_hours (default 2).
#
# Loaded automatically from callback_plugins/ next to the playbooks (no ansible.cfg change).

from __future__ import annotations

import atexit
import os
import subprocess
import sys

from ansible import context
from ansible.plugins.callback import CallbackBase

DOCUMENTATION = """
    name: maintenance_silence
    type: aggregate
    short_description: Lift the Grafana maintenance silence even when a run fails
    description:
      - Runs maintenance-silence-end.yml at exit if maintenance-silence-start.yml ran and the end play did not finish.
"""

START_PLAY = "Start Maintenance Silence"
LIFTED_TASK = "Maintenance Silence Lifted"
GUARD = "HOMELAB_MAINTENANCE_SILENCE_CLEANUP"


class CallbackModule(CallbackBase):
    CALLBACK_VERSION = 2.0
    CALLBACK_TYPE = "aggregate"
    CALLBACK_NAME = "maintenance_silence"
    CALLBACK_NEEDS_ENABLED = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._started = False
        self._lifted = False
        self._playbook_dir = None
        if not os.environ.get(GUARD):
            atexit.register(self._cleanup)

    def v2_playbook_on_start(self, playbook):
        self._playbook_dir = os.path.dirname(os.path.abspath(playbook._file_name))

    def v2_playbook_on_play_start(self, play):
        if play.get_name().strip() == START_PLAY:
            self._started = True

    def v2_runner_on_ok(self, result):
        if result.task_name == LIFTED_TASK:
            self._lifted = True

    def _cleanup(self):
        if not self._started or self._lifted or not self._playbook_dir:
            return
        end = os.path.join(self._playbook_dir, "maintenance-silence-end.yml")
        # The ansible-playbook next to the running one (the repo's .venv).
        cmd = [os.path.join(os.path.dirname(sys.argv[0]), "ansible-playbook"), end]
        args = context.CLIARGS
        for inv in args.get("inventory") or ():
            cmd += ["-i", inv]
        for vault_file in args.get("vault_password_files") or ():
            cmd += ["--vault-password-file", vault_file]
        if args.get("ask_vault_pass"):
            cmd.append("--ask-vault-pass")
        sys.stderr.write("\nRun ended before the Grafana silence was lifted; lifting it now...\n")
        try:
            r = subprocess.run(cmd, cwd=self._playbook_dir, env={**os.environ, GUARD: "1"},
                           timeout=300, check=False, capture_output=True, text=True)
            # Ansible's own output pipe is gone by now, so echo the nested run on stderr.
            sys.stderr.write(r.stdout)
        except (OSError, subprocess.SubprocessError, KeyboardInterrupt) as err:  # never mask the run's own exit
            sys.stderr.write(f"Could not lift the Grafana silence ({err}); it expires on its own.\n")
