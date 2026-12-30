"""The model, behind one small interface, so tests never call Amazon Bedrock.

Both classes have converse(messages, system, tools=None) and return a dict in the Bedrock
Converse response shape: {"output": {"message": {...}}, "stopReason": ..., "usage": {...}}.

- BedrockModel: the real one (boto3 bedrock-runtime Converse API).
- ScriptedModel: replies from a list you give it, and records what it was sent. Tests use it.
"""
import json
import os

DEFAULT_MODEL_ID = os.environ.get("DEALS_MODEL_ID", "us.amazon.nova-lite-v1:0")


class BedrockModel:
    def __init__(self, model_id=None, region=None, max_tokens=800):
        import boto3  # only needed for the real model

        self.model_id = model_id or DEFAULT_MODEL_ID
        self.max_tokens = max_tokens
        # The region is a parameter: --region, AWS_REGION, or your profile's region.
        self.client = boto3.client("bedrock-runtime", region_name=region)

    def converse(self, messages, system, tools=None):
        kw = {"modelId": self.model_id, "messages": messages, "system": [{"text": system}],
              "inferenceConfig": {"maxTokens": self.max_tokens}}
        if tools:
            kw["toolConfig"] = {"tools": tools}
        return self.client.converse(**kw)


def text_reply(text):
    """A Converse-shaped reply holding one text block."""
    return {"output": {"message": {"role": "assistant", "content": [{"text": text}]}},
            "stopReason": "end_turn", "usage": {"inputTokens": 0, "outputTokens": 0}}


def tool_reply(name, tool_input, tool_use_id="t1", text=None):
    """A Converse-shaped reply asking for one tool call."""
    content = ([{"text": text}] if text else []) + [
        {"toolUse": {"toolUseId": tool_use_id, "name": name, "input": tool_input}}]
    return {"output": {"message": {"role": "assistant", "content": content}},
            "stopReason": "tool_use", "usage": {"inputTokens": 0, "outputTokens": 0}}


class ScriptedModel:
    """Returns the scripted replies in order. Each item is a reply dict, a str (a text reply),
    or a function(messages) -> reply. `calls` keeps (messages, system, tools) per call."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def converse(self, messages, system, tools=None):
        self.calls.append((json.loads(json.dumps(messages)), system, tools))
        if not self.replies:
            raise AssertionError("ScriptedModel ran out of replies")
        r = self.replies.pop(0)
        if callable(r):
            r = r(messages)
        return text_reply(r) if isinstance(r, str) else r


class FakeModel:
    """For a local run with no AWS (`--fake-model`): home picks fall back to the candidate
    list, and the manager chat says it cannot draft."""

    def converse(self, messages, system, tools=None):
        if tools:
            return text_reply("Fake model: I cannot draft rules. Start the server without --fake-model "
                              "to use Amazon Bedrock.")
        return text_reply("(fake model: no ranking)")  # not JSON, so picks use the candidate order


def reply_text(response):
    """All text blocks of a Converse response, joined."""
    return "".join(c.get("text", "") for c in response["output"]["message"]["content"])
