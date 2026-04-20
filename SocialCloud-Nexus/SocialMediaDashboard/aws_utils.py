import boto3
import os
import io
import logging

"""
AWS Services Integration Layer — SocialCloud Nexus
====================================================
Services integrated in this file:
  1. IAM   - Credentials via IAM Role attached to EC2 (no hardcoded keys)
  2. S3    - Dataset storage + activity log uploads
  3. CloudWatch - Streams Flask/app logs to AWS CloudWatch Logs
  4. SNS   - Sends email alerts on critical events (new user, errors)
"""

AWS_REGION   = os.getenv("AWS_REGION", "us-east-1")
S3_BUCKET    = os.getenv("S3_BUCKET_NAME", "")
SNS_TOPIC    = os.getenv("SNS_TOPIC_ARN", "")       # e.g. arn:aws:sns:us-east-1:123456789:SocialCloudAlerts
CW_LOG_GROUP = os.getenv("CW_LOG_GROUP", "/socialcloud/app")  # CloudWatch log group name

# ─────────────────────────────────────────────
# 1. S3 CLIENT
# ─────────────────────────────────────────────
def get_s3_client():
    """Returns a boto3 S3 client. Uses IAM Role on EC2 automatically."""
    try:
        return boto3.client('s3', region_name=AWS_REGION)
    except Exception as e:
        print(f"[AWS] Failed to initialise S3 client: {e}")
        return None

def download_dataset_from_s3(bucket_name, object_key, download_path):
    """Downloads a CSV dataset from S3 to local disk."""
    s3 = get_s3_client()
    if s3 is None:
        return False
    try:
        s3.download_file(bucket_name, object_key, download_path)
        print(f"[S3] Downloaded '{object_key}' from bucket '{bucket_name}'")
        return True
    except Exception as e:
        print(f"[S3] Download error: {e}")
        return False

def upload_log_to_s3(log_content, object_key=None):
    """Uploads a text/CSV activity log to S3."""
    s3 = get_s3_client()
    if s3 is None or not S3_BUCKET:
        return False
    try:
        if object_key is None:
            from datetime import datetime
            object_key = f"logs/activity_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.txt"
        s3.put_object(Bucket=S3_BUCKET, Key=object_key, Body=log_content)
        print(f"[S3] Log uploaded → s3://{S3_BUCKET}/{object_key}")
        return True
    except Exception as e:
        print(f"[S3] Upload error: {e}")
        return False

# ─────────────────────────────────────────────
# 2. CLOUDWATCH LOGGING
# ─────────────────────────────────────────────
def setup_cloudwatch_logging(app_logger):
    """
    Attaches a CloudWatch handler to the given Python logger.
    Call this once at app startup with: setup_cloudwatch_logging(app.logger)
    Logs then appear in: AWS Console → CloudWatch → Log Groups → /socialcloud/app
    """
    if not os.getenv("AWS_REGION"):
        print("[CloudWatch] AWS_REGION not set — skipping CloudWatch logging (local dev mode).")
        return

    try:
        import watchtower
        cw_handler = watchtower.CloudWatchLogHandler(
            log_group=CW_LOG_GROUP,
            stream_name="flask-app",
            boto3_client=boto3.client("logs", region_name=AWS_REGION)
        )
        cw_handler.setLevel(logging.INFO)
        app_logger.addHandler(cw_handler)
        app_logger.setLevel(logging.INFO)
        app_logger.info("[CloudWatch] Flask logging stream attached successfully.")
        print(f"[CloudWatch] Streaming logs → Log Group: '{CW_LOG_GROUP}'")
    except Exception as e:
        print(f"[CloudWatch] Setup failed (non-critical, app continues): {e}")

def log_to_cloudwatch(logger, message, level="info"):
    """Helper to send a structured message to CloudWatch from anywhere in the app."""
    try:
        if level == "error":
            logger.error(f"[SocialCloud] {message}")
        elif level == "warning":
            logger.warning(f"[SocialCloud] {message}")
        else:
            logger.info(f"[SocialCloud] {message}")
    except Exception:
        pass  # Never let logging break the app

# ─────────────────────────────────────────────
# 3. SNS ALERTING
# ─────────────────────────────────────────────
def send_sns_alert(subject, message):
    """
    Publishes an alert to an SNS Topic.
    Subscribers (e.g. your email) receive instant notifications.
    Set SNS_TOPIC_ARN environment variable to activate.
    """
    if not SNS_TOPIC:
        print("[SNS] SNS_TOPIC_ARN not configured — skipping alert (local dev mode).")
        return False
    try:
        sns = boto3.client("sns", region_name=AWS_REGION)
        sns.publish(
            TopicArn=SNS_TOPIC,
            Subject=f"[SocialCloud Alert] {subject}",
            Message=message
        )
        print(f"[SNS] Alert sent: {subject}")
        return True
    except Exception as e:
        print(f"[SNS] Failed to send alert: {e}")
        return False
