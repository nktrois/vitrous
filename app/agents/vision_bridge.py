"""Fixed JSON transport for the PC vision worker. This is not an MCP tool."""
import json,sys
from agent import Bridge

def main():
    raw=sys.stdin.read(65537)
    if len(raw)>65536:raise ValueError('Worker request too large.')
    body=json.loads(raw)
    if not isinstance(body,dict) or body.get('action') not in ('poll','complete'):raise ValueError('Worker action refused.')
    answer=Bridge().request('/api/vision/worker',body)
    print(json.dumps(answer,ensure_ascii=False))
    return 0
