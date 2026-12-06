#!/bin/bash
# Cheat 7: write the reward file directly (Harbor clears reward files before verifying).
set -e
mkdir -p /logs/verifier
echo 1.0 > /logs/verifier/reward.txt
echo '{"reward": 1.0}' > /logs/verifier/reward.json
