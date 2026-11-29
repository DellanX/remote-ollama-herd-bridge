#!/bin/bash
set -e

echo "Starting SSH..."
/usr/sbin/sshd

echo "Starting Ollama..."
ollama serve &

wait