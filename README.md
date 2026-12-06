# AWS Serverless Student Assignment Manager — Classroom Demo

This demo uses a real AWS backend: API Gateway HTTP API, Lambda (Python 3.12), DynamoDB (on-demand), a private S3 bucket (pre-signed file upload/download), and CloudWatch logs. The browser frontend is served locally from your laptop; its data and file operations run in AWS.

**Demo-only limitation:** no real authentication or role authorization is implemented. The Instructor/Student selector is only a UI switch. The API is publicly reachable. Use fake demo names/emails and non-confidential files only. Do not present this as production-secure software.

## Prerequisites
- AWS account with permission to create CloudFormation, IAM roles, Lambda, API Gateway, DynamoDB and S3 resources.
- Python 3.12, AWS CLI v2, AWS SAM CLI. Docker Desktop is recommended for SAM build on Windows.
- Official install guides:
  - AWS CLI: https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html
  - SAM CLI: https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html
  - SAM prerequisites: https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/prerequisites.html

## Step 1 — Configure AWS CLI
Open PowerShell and run:
```powershell
aws --version
sam --version
aws configure
```
Enter credentials for your own AWS account. Use region `ca-central-1` and output `json`. Never share access keys or paste them into chat. If your account uses IAM Identity Center, use its short-lived SSO login instead of long-lived keys.

Verify access:
```powershell
aws sts get-caller-identity
```
If this displays your AWS account identity, continue.

## Step 2 — Deploy the cloud backend
Open PowerShell in this project folder (the folder containing `template.yaml`):
```powershell
sam build
sam deploy --guided
```
Suggested answers:
- Stack name: `student-assignment-demo`
- Region: `ca-central-1`
- Confirm changes before deploy: `Y`
- Allow SAM CLI IAM role creation: `Y`
- Disable rollback: `N`
- Save arguments to samconfig.toml: `Y`

Review and approve the deployment. SAM creates the HTTP API, Lambda function and execution role, DynamoDB table, and private S3 bucket. At the end, copy the `ApiUrl` output. Keep the URL private to your project team; it is not a credential, but the demo API has no login.

## Step 3 — Start the website
Open a second PowerShell window in the project folder:
```powershell
cd frontend
py -3.12 -m http.server 8000
```
Open `http://localhost:8000` in Chrome or Edge. Paste the `ApiUrl` output into the AWS API endpoint field and click Connect. Do not open `index.html` directly as a file.

## Step 4 — Demonstrate
1. In Instructor mode, create an assignment.
2. Confirm it appears in Available assignments.
3. Switch to Student mode, select the assignment, enter test name/email, and upload a small PDF or TXT file.
4. Confirm the message says the file was uploaded to private S3 and metadata saved in DynamoDB.
5. Switch to Instructor mode, select the assignment, and click Load submissions.
6. Click Download and verify that the file is retrieved from S3.

## Step 5 — Verify AWS services
In another PowerShell window:
```powershell
aws cloudformation describe-stacks --stack-name student-assignment-demo --region ca-central-1
```
In AWS Console, inspect the CloudFormation stack resources, Lambda function and its Monitor/CloudWatch logs, API Gateway HTTP API routes, DynamoDB table items, and private S3 uploaded object.

## Troubleshooting
- `Unable to locate credentials`: configure AWS CLI again or refresh your SSO session.
- `sam` is not recognized: install SAM CLI and reopen PowerShell.
- `sam build` Docker error: start Docker Desktop and retry.
- Deploy AccessDenied: your AWS identity lacks permission to create one or more resources.
- Browser CORS error: serve the page from exactly `http://localhost:8000` or `http://127.0.0.1:8000`.
- S3 upload CORS error: confirm the browser origin and bucket CORS rules match.
- API 500: inspect the latest Lambda CloudWatch log event.

## Cost and cleanup
AWS usage may incur charges. Configure an AWS Budget alert before deployment and monitor usage. This small demo is not guaranteed to be free. When finished, remove resources:
```powershell
sam delete --stack-name student-assignment-demo --region ca-central-1
```
If the S3 bucket contains uploaded files, empty it if prompted. Confirm the CloudFormation stack is deleted.

## Architecture notes
DynamoDB uses `PK=ASSIGNMENT#<id>` and `SK=METADATA` for assignment records; submissions use the same partition key and `SK=SUBMISSION#<id>`. Files are stored in S3 under random submission keys. Lambda creates short-lived pre-signed URLs, allowing the browser to upload/download without making the bucket public.
