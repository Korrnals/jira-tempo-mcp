#!/bin/bash
for user in hermes root ubuntu abyss admin rancher; do
  for key in /var/home/abyss/.ssh/abyss /var/home/abyss/.ssh/ansible /var/home/abyss/.ssh/ansible-keyauto; do
    r=$(timeout 10 ssh -i $key -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=6 $user@abyss-ai-agent 'echo LOGIN_OK $(hostname)' 2>/dev/null)
    if [ -n "$r" ]; then
      echo "=== $user / $(basename $key) ==="
      echo "$r"
      exit 0
    fi
  done
done
echo NO_PASSWORDLESS_SSH
