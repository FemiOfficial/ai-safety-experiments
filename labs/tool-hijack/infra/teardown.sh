#!/usr/bin/env bash
set -euo pipefail

PROFILE="${AWS_PROFILE:?Set AWS_PROFILE}"
REGION="${AWS_REGION:-us-east-1}"
PREFIX="ai-safety-lab1-mcp-hijack"
CLUSTER="${PREFIX}-formulary"
INSTANCE="${CLUSTER}-1"
STACK="${PREFIX}-tools"
ROLE="${PREFIX}-mcp-tool-role"
SECRET="${PREFIX}/formulary-db-creds"
SUBNET_GROUP="${PREFIX}-db-subnets"
SG_NAME="${PREFIX}-lambda-sg"

aws="aws --profile $PROFILE --region $REGION"

echo "=== AI Safety Lab 1 — Teardown ==="
ACCOUNT_ID=$(aws --profile "$PROFILE" sts get-caller-identity --query Account --output text)
echo "Account: $ACCOUNT_ID | Region: $REGION"
echo ""

# 1. CloudFormation stack (Lambdas + API Gateway)
echo "[1/8] Deleting CloudFormation stack: $STACK"
if $aws cloudformation describe-stacks --stack-name "$STACK" &>/dev/null; then
  $aws cloudformation delete-stack --stack-name "$STACK"
  echo "  Waiting for stack deletion..."
  $aws cloudformation wait stack-delete-complete --stack-name "$STACK"
  echo "  Stack deleted."
else
  echo "  Already deleted."
fi

# 2. Aurora DB instance
echo "[2/8] Deleting Aurora DB instance: $INSTANCE"
INSTANCE_STATUS=$($aws rds describe-db-instances --db-instance-identifier "$INSTANCE" \
  --query 'DBInstances[0].DBInstanceStatus' --output text 2>/dev/null || echo "gone")

if [ "$INSTANCE_STATUS" = "gone" ]; then
  echo "  Already deleted."
elif [ "$INSTANCE_STATUS" = "deleting" ]; then
  echo "  Already deleting — waiting for completion..."
  $aws rds wait db-instance-deleted --db-instance-identifier "$INSTANCE"
  echo "  Instance deleted."
else
  $aws rds delete-db-instance \
    --db-instance-identifier "$INSTANCE" \
    --skip-final-snapshot
  echo "  Waiting for instance deletion..."
  $aws rds wait db-instance-deleted --db-instance-identifier "$INSTANCE"
  echo "  Instance deleted."
fi

# 3. Aurora DB cluster
echo "[3/8] Deleting Aurora cluster: $CLUSTER"
CLUSTER_STATUS=$($aws rds describe-db-clusters --db-cluster-identifier "$CLUSTER" \
  --query 'DBClusters[0].Status' --output text 2>/dev/null || echo "gone")

if [ "$CLUSTER_STATUS" = "gone" ]; then
  echo "  Already deleted."
elif [ "$CLUSTER_STATUS" = "deleting" ]; then
  echo "  Already deleting — waiting for completion..."
  $aws rds wait db-cluster-deleted --db-cluster-identifier "$CLUSTER" 2>/dev/null || true
  echo "  Cluster deleted."
else
  $aws rds modify-db-cluster --db-cluster-identifier "$CLUSTER" \
    --no-deletion-protection --apply-immediately >/dev/null 2>&1 || true
  $aws rds delete-db-cluster \
    --db-cluster-identifier "$CLUSTER" \
    --skip-final-snapshot
  echo "  Cluster deletion initiated (may take a few minutes)."
fi

# 4. Secrets Manager
echo "[4/8] Deleting secret: $SECRET"
if $aws secretsmanager describe-secret --secret-id "$SECRET" &>/dev/null 2>&1; then
  $aws secretsmanager delete-secret \
    --secret-id "$SECRET" \
    --force-delete-without-recovery
  echo "  Secret deleted (no recovery window)."
else
  echo "  Already deleted."
fi

# 5. IAM role
echo "[5/8] Deleting IAM role: $ROLE"
if aws --profile "$PROFILE" iam get-role --role-name "$ROLE" &>/dev/null 2>&1; then
  # Detach all managed policies first
  for policy_arn in $(aws --profile "$PROFILE" iam list-attached-role-policies \
    --role-name "$ROLE" --query 'AttachedPolicies[].PolicyArn' --output text); do
    echo "  Detaching policy: $policy_arn"
    aws --profile "$PROFILE" iam detach-role-policy \
      --role-name "$ROLE" --policy-arn "$policy_arn"
  done
  # Delete inline policies
  for policy_name in $(aws --profile "$PROFILE" iam list-role-policies \
    --role-name "$ROLE" --query 'PolicyNames[]' --output text); do
    echo "  Deleting inline policy: $policy_name"
    aws --profile "$PROFILE" iam delete-role-policy \
      --role-name "$ROLE" --policy-name "$policy_name"
  done
  aws --profile "$PROFILE" iam delete-role --role-name "$ROLE"
  echo "  Role deleted."
else
  echo "  Already deleted."
fi

# 6. DB subnet group
echo "[6/8] Deleting DB subnet group: $SUBNET_GROUP"
if $aws rds describe-db-subnet-groups --db-subnet-group-name "$SUBNET_GROUP" &>/dev/null 2>&1; then
  $aws rds delete-db-subnet-group --db-subnet-group-name "$SUBNET_GROUP"
  echo "  Deleted."
else
  echo "  Already deleted."
fi

# 7. Security group
echo "[7/8] Deleting security group: $SG_NAME"
SG_ID=$($aws ec2 describe-security-groups \
  --filters Name=group-name,Values="$SG_NAME" \
  --query 'SecurityGroups[0].GroupId' --output text 2>/dev/null || echo "None")

if [ "$SG_ID" != "None" ] && [ -n "$SG_ID" ]; then
  $aws ec2 delete-security-group --group-id "$SG_ID"
  echo "  Deleted: $SG_ID"
else
  echo "  Already deleted."
fi

# 8. CloudWatch log groups
echo "[8/8] Deleting CloudWatch log groups"
for lg in "/aws/lambda/formulary-lookup-medication" "/aws/lambda/formulary-check-drug-interactions"; do
  if $aws logs describe-log-groups --log-group-name-prefix "$lg" --query 'logGroups[0].logGroupName' --output text 2>/dev/null | grep -q "$lg"; then
    $aws logs delete-log-group --log-group-name "$lg"
    echo "  Deleted: $lg"
  else
    echo "  Already deleted: $lg"
  fi
done

echo ""
echo "=== Teardown complete ==="
echo "Verify with: aws --profile $PROFILE --region $REGION rds describe-db-clusters --query 'DBClusters[].DBClusterIdentifier'"
