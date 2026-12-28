"""Owns one browser and its throwaway profile, so that neither outlives the script that uses them.

    python keep.py <profile folder> <browser> [argument ...]

Standard input is a pipe from that script. It ends when the script closes it, and also when the
script is killed, which leaves the script no chance to clean up. Then the browser gets a moment to
close by itself, is stopped, and the profile, which holds the signed-in session, is deleted. If
this process is killed as well, the profile stays until cdp.py finds it at a later start.
"""

import os
import shutil
import subprocess
import sys
import time


def main():
    profile, command = sys.argv[1], sys.argv[2:]
    browser = None
    try:
        browser = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        sys.stdin.buffer.read()
        browser.wait(4)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        pass
    finally:
        if browser and browser.poll() is None:
            browser.kill()
            browser.wait()
        # The browser's other processes hold files in the profile for a moment longer.
        for _ in range(50):
            shutil.rmtree(profile, ignore_errors=True)
            if not os.path.exists(profile):
                break
            time.sleep(0.2)


if __name__ == "__main__":
    main()
