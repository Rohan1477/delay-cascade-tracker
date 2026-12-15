# Deploying to AWS

One Lambda function with a public function URL. The zip holds the API, the page and the read-only
database, so there is no server, database service or domain to set up.

**Nothing here has been run against a real AWS account.** The zip has been tested in AWS's own Lambda
image on a local machine. The commands follow the AWS documentation as read in December 2026.

## Cost

At 512 MB, US East (N. Virginia) prices are $0.20 per million requests and $0.0000166667 per
GB-second ([Lambda pricing](https://aws.amazon.com/lambda/pricing/)).

| Case | Estimate per month |
|---|---|
| 10,000 requests at 0.2 seconds each | about $0.02, before any free tier |
| Worst case with the limit in step 4: 5 copies busy all month, 50 requests a second | about $135 |

The second row is why steps 1 and 4 matter: the URL is public, so anyone can call it. Step 4 also caps
the request rate, at [10 a second per copy](https://docs.aws.amazon.com/lambda/latest/dg/urls-configuration.html).

Data transfer and log storage are extra. Normal demo traffic is far below the
[100 GB a month AWS gives free](https://aws.amazon.com/ec2/pricing/on-demand/), but under a sustained
flood data transfer could cost more than the figure above.

## Before you start

- An AWS account, and [AWS CLI version 2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html)
  signed in to it
- The database built with `.venv/bin/python -m pipeline`

```bash
export AWS_REGION=us-east-1
export NAME=delay-cascade-tracker
export ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
deploy/build_zip.sh
deploy/check_zip.sh     # optional, needs Docker
```

## 1. Set a budget alert

Replace the email address. This sends a warning at $1; it does not stop spending.

```bash
aws budgets create-budget --account-id "$ACCOUNT" \
  --budget '{"BudgetName":"delay-cascade-tracker","BudgetLimit":{"Amount":"1","Unit":"USD"},"TimeUnit":"MONTHLY","BudgetType":"COST"}' \
  --notifications-with-subscribers '[{"Notification":{"NotificationType":"ACTUAL","ComparisonOperator":"GREATER_THAN","Threshold":100},"Subscribers":[{"SubscriptionType":"EMAIL","Address":"you@example.com"}]}]'
```

The budget covers the whole account, not only this function.

## 2. Create the role

The function only needs permission to write logs.

```bash
aws iam create-role --role-name "$NAME" --assume-role-policy-document \
  '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}'
aws iam attach-role-policy --role-name "$NAME" \
  --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
aws logs create-log-group --log-group-name "/aws/lambda/$NAME"
aws logs put-retention-policy --log-group-name "/aws/lambda/$NAME" --retention-in-days 14
```

## 3. Create the function

If this says the role cannot be assumed, wait ten seconds and run it again.

```bash
aws lambda create-function --function-name "$NAME" \
  --runtime python3.12 --architectures x86_64 \
  --handler api.lambda_handler.handler \
  --memory-size 512 --timeout 10 \
  --role "arn:aws:iam::$ACCOUNT:role/$NAME" \
  --zip-file fileb://deploy/build/lambda.zip
```

## 4. Limit how many copies can run

```bash
aws lambda get-account-settings --query AccountLimit.ConcurrentExecutions
aws lambda put-function-concurrency --function-name "$NAME" --reserved-concurrent-executions 5
```

AWS keeps 100 unreserved for the account, so the second command needs the first to print 105 or more.
New accounts can start with a lower limit. In that case skip the second command: the account limit is
the cap, and the worst-case cost scales with it.

## 5. Make it public

Function URLs created since October 2025 need both permissions
([AWS documentation](https://docs.aws.amazon.com/lambda/latest/dg/urls-auth.html)). With only the
first, visitors get a 403 error.

```bash
aws lambda add-permission --function-name "$NAME" --statement-id PublicUrl \
  --action lambda:InvokeFunctionUrl --principal '*' --function-url-auth-type NONE
aws lambda add-permission --function-name "$NAME" --statement-id PublicInvoke \
  --action lambda:InvokeFunction --principal '*' --invoked-via-function-url
export URL=$(aws lambda create-function-url-config --function-name "$NAME" --auth-type NONE \
  --query FunctionUrl --output text)
curl "${URL}health"     # {"status":"ok"}
echo "$URL"             # open this in a browser
```

The first visit after a quiet period is slower, because Lambda has to start a copy.

## Update it

```bash
deploy/build_zip.sh
aws lambda update-function-code --function-name "$NAME" --zip-file fileb://deploy/build/lambda.zip
```

## Switch it off quickly

This blocks every request without deleting anything:

```bash
aws lambda put-function-concurrency --function-name "$NAME" --reserved-concurrent-executions 0
```

## Remove everything

```bash
aws lambda delete-function-url-config --function-name "$NAME"
aws lambda delete-function --function-name "$NAME"
aws logs delete-log-group --log-group-name "/aws/lambda/$NAME"
aws iam detach-role-policy --role-name "$NAME" \
  --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
aws iam delete-role --role-name "$NAME"
aws budgets delete-budget --account-id "$ACCOUNT" --budget-name delay-cascade-tracker
```
