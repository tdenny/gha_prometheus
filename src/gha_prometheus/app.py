import os
from flask import abort, Flask, request, jsonify, Response
from prometheus_client import generate_latest

from gha_prometheus.collector import StoreCollector
from gha_prometheus.metrics_auth import verify_metrics_token
from gha_prometheus.store_config import metric_store
from gha_prometheus.webhook_signature import verify_signature
from gha_prometheus.workflow_job_consumer import consume_workflow_job_event
from gha_prometheus.workflow_run_consumer import consume_workflow_run_event

app = Flask(__name__)
collector = StoreCollector(metric_store)

@app.route('/webhook', methods=['POST'])
def receive_webhook():
    """
    Receive the workflow_run webhook event
    """
    # Verify before acting on anything else in the request
    verify_signature(request.get_data(),
                     request.headers.get('X-Hub-Signature-256'))

    event = request.headers.get('X-GitHub-Event')
    if not event:
        return jsonify({"status": "error",
                        "message": "Missing X-GitHub-Event header"}), 400

    payload = request.get_json()
    if event == "workflow_run":
        consume_workflow_run_event(payload)
    elif event == "workflow_job":
        consume_workflow_job_event(payload)

    return jsonify({"status": "success"}), 200

@app.route('/metrics', methods=['GET'])
def metrics():
    verify_metrics_token(request.headers.get('Authorization'))

    return Response(generate_latest(collector), mimetype='text/plain; version=0.0.4; charset=utf-8')

if __name__ == '__main__':
    app.run(debug=True, port=5000)
