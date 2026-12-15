#!/bin/bash
for user in root ubuntu abyss rancher admin; do
  for key in /var/home/abyss/.ssh/abyss /var/home/abyss/.ssh/ansible /var/home/abyss/.ssh/ansible-keyauto; do
    res=$(timeout 12 ssh -i $key -o BatchMode=yes -o StrictHostKeyChecking=no -o ConnectTimeout=8 -o UserKnownHostsFile=/dev/null $user@192.168.1.72 'echo LOGIN_OK $(hostname); ls /var/lib/rancher/k3s/server 2>/dev/null | head -2; which k3s kubectl 2>/dev/null' 2>/dev/null)
    if [ -n "$res" ]; then
      echo "=== $user with $(basename $key) ==="
      echo "$res"
      exit 0
    fi
  done
done
echo "NO_PASSWORDLESS_SSH"
