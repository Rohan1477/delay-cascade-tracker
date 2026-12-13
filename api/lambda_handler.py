"""AWS Lambda entry point. Set the function's handler to api.lambda_handler.handler."""

from mangum import Mangum

from api.main import app

# Mangum turns Lambda events into web requests. The app has no startup or shutdown
# code, so the "lifespan" step that would run it is off.
handler = Mangum(app, lifespan="off")
