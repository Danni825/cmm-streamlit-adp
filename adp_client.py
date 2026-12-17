"""ADP v2 SSE client for the existing cmm_streamlit_v1 workflow.

Reference: https://cloud.tencent.com/document/product/1759/129202
"""
import json
import re
import uuid
import requests

API_URL = 'https://wss.lke.cloud.tencent.com/adp/v2/chat'
PROTOCOL = 'cmm_streamlit_v1'
EVENT_PROTOCOL = 'cmm_streamlit_event_v1'


class ADPError(RuntimeError):
    pass


def find_business_response(value, request_id, protocol=PROTOCOL, depth=0):
    if depth > 12:
        return None
    if isinstance(value, dict):
        if (value.get('protocol') == protocol and value.get('request_id') == request_id
                and isinstance(value.get('ok'), bool) and isinstance(value.get('status'), str)
                and isinstance(value.get('data'), dict)):
            return value
        for key in ('response_json', 'form_output', 'Output', 'outputList', 'output', 'content'):
            if key in value:
                found = find_business_response(value[key], request_id, protocol, depth+1)
                if found:
                    return found
    elif isinstance(value, list):
        for item in reversed(value):
            found = find_business_response(item, request_id, protocol, depth+1)
            if found:
                return found
    elif isinstance(value, str):
        try:
            decoded = json.loads(value)
        except (ValueError, TypeError):
            decoder = json.JSONDecoder()
            found = None
            index = 0
            while index < len(value):
                index = value.find('{', index)
                if index < 0:
                    break
                try:
                    decoded, consumed = decoder.raw_decode(value[index:])
                except ValueError:
                    index += 1
                    continue
                found = find_business_response(decoded, request_id, protocol, depth+1) or found
                index += consumed
            return found
        else:
            return find_business_response(decoded, request_id, protocol, depth+1)
    return None


def extract_partial_report(text, request_id=None, protocol=PROTOCOL):
    """Best-effort extraction of the report string from a possibly-incomplete
    business envelope. The workflow streams one JSON reply; while it is still
    arriving json.loads fails, so we scan for the last "report" value by hand
    and unescape it. Returns '' until a usable fragment appears.
    """
    if not isinstance(text, str) or not text:
        return ''
    at = text.rfind('"report"')
    if at < 0:
        return ''
    colon = text.find(':', at + len('"report"'))
    if colon < 0:
        return ''
    i = colon + 1
    while i < len(text) and text[i] in ' \r\n\t':
        i += 1
    if i >= len(text) or text[i] != '"':
        return ''
    i += 1
    out = []
    while i < len(text):
        ch = text[i]
        if ch == '"':
            break
        if ch == '\\':
            if i + 1 >= len(text):
                break
            nxt = text[i + 1]
            simple = {'n': '\n', 'r': '\r', 't': '\t', 'b': '\b', 'f': '\f', '"': '"', '\\': '\\', '/': '/'}
            if nxt in simple:
                out.append(simple[nxt])
                i += 2
                continue
            if nxt == 'u' and i + 5 < len(text):
                hexpart = text[i + 2:i + 6]
                try:
                    out.append(chr(int(hexpart, 16)))
                    i += 6
                    continue
                except ValueError:
                    pass
            i += 2
            continue
        out.append(ch)
        i += 1
    return ''.join(out)


def sse_events(lines):
    """Read SSE framing, including comments and multi-line data fields."""
    name, data = '', []
    for line in lines:
        if isinstance(line, bytes):
            line = line.decode('utf-8')
        line = line.rstrip('\r\n').lstrip('\ufeff')
        if not line:
            if data:
                yield name, '\n'.join(data)
            name, data = '', []
        elif line.startswith(':'):
            continue
        elif line.startswith('event:'):
            name = line[6:].lstrip(' ')
        elif line.startswith('data:'):
            data.append(line[5:].lstrip(' '))
    if data:
        yield name, '\n'.join(data)


class ResponseCollector:
    def __init__(self, request_id, on_event=None, on_delta=None):
        self.request_id = request_id
        self.on_event = on_event
        self.on_delta = on_delta
        self.message_types = {}
        self.parts = {}
        self.result = None
        self.seen_events = set()
        self.failure = None

    def inspect(self, text):
        result = find_business_response(text, self.request_id)
        if result:
            self.result = result
        event = find_business_response(text, self.request_id, EVENT_PROTOCOL)
        if event and self.on_event:
            signature = json.dumps(event, sort_keys=True, ensure_ascii=False)
            if signature not in self.seen_events:
                self.seen_events.add(signature)
                self.on_event(event)

    def inspect_parts(self, message_id):
        for (mid, _), text in self.parts.items():
            if mid != message_id:
                continue
            # 业务信封只在 reply 消息里解析，避免把 request_ack 当成回复。
            if self.message_types.get(message_id) == 'reply':
                self.inspect(text)
            # 流式正文提取不依赖类型标记：delta 可能早于 message.added 到达。
            if self.on_delta:
                try:
                    preview = extract_partial_report(text, self.request_id)
                    if preview and (not hasattr(self, '_last_delta') or preview != self._last_delta):
                        self._last_delta = preview
                        self.on_delta(preview)
                except Exception:
                    # 流式呈现失败不得影响业务响应收集与报告生成。
                    pass

    def message(self, message, default_id=''):
        if not isinstance(message, dict):
            return
        mid = message.get('MessageId') or default_id
        self.message_types[mid] = message.get('Type', '')
        if message.get('Type') != 'reply':
            return
        for index, content in enumerate(message.get('Contents') or []):
            if content.get('Type') in ('text', 'json_text') and isinstance(content.get('Text'), str):
                self.parts[(mid,index)] = content['Text']
        self.inspect_parts(mid)

    def consume(self, kind, event):
        kind = event.get('Type') or kind
        if kind == 'error':
            error = event.get('Error') or {}
            self.failure = 'ADP 错误 %s：%s' % (error.get('Code', ''), error.get('Message', '调用失败'))
        elif kind in ('message.added', 'message.processing', 'message.done'):
            self.message(event.get('Message'), event.get('MessageId',''))
        elif kind == 'content.added':
            content = event.get('Content') or {}
            if content.get('Type') in ('text', 'json_text') and isinstance(content.get('Text'),str):
                mid = event.get('MessageId','')
                self.parts[(mid,event.get('ContentIndex',0))] = content['Text']
                self.inspect_parts(mid)
        elif kind in ('text.delta', 'text.replace'):
            mid = event.get('MessageId','')
            key = (mid, event.get('ContentIndex',0))
            text = event.get('Text')
            if isinstance(text,str):
                self.parts[key] = (self.parts.get(key,'') + text) if kind=='text.delta' else text
                self.inspect_parts(mid)
        elif kind == 'response.completed':
            response = event.get('Response') or {}
            for message in response.get('Messages') or []:
                self.message(message)
            if response.get('Status') in ('failed','stop'):
                self.failure = 'ADP 运行未完成：' + str(response.get('StatusDesc') or response['Status'])
        # request_ack contains the user's own input and must never be used as a reply.


def call_workflow(app_key, user_id, action, *, on_event=None, on_delta=None, timeout=300, **payload):
    if not isinstance(app_key,str) or not app_key.strip() or '填写' in app_key:
        raise ADPError('请先配置已发布 ADP 应用的 ADP_APP_KEY。')
    if not user_id:
        raise ADPError('缺少当前用户标识。')
    request_id = str(uuid.uuid4())
    envelope = dict(payload, protocol=PROTOCOL, action=action, request_id=request_id)
    body = {'RequestId':request_id, 'ConversationId':str(uuid.uuid4()),
            'AppKey':app_key.strip(), 'UserId':user_id, 'VisitorId':user_id,
            'Contents':[{'Type':'text','Text':json.dumps(envelope,ensure_ascii=False,allow_nan=False)}],
            'Stream':'enable','Incremental':True,'WorkflowStatus':'enable'}
    # Each call gets a fresh ADP conversation. Business state is carried by the
    # workflow's session_token, record_ticket, patient_context and screening_report.
    collector = ResponseCollector(request_id,on_event,on_delta)
    secrets = [app_key, payload.get('session_token'), payload.get('record_ticket'), payload.get('identity_context')]
    form = payload.get('form_data') or {}
    if isinstance(form,dict):
        secrets.extend([form.get('access_code'),form.get('phone')])
    def safe(text):
        text = str(text)
        for secret in secrets:
            if isinstance(secret,str) and secret:
                text = text.replace(secret,'[已隐藏]')
        return text[:600]
    try:
        # No automatic retries: a screen request can already have created a record.
        with requests.post(API_URL,json=body,headers={'Content-Type':'application/json'},
                           stream=True,timeout=(15,timeout)) as response:
            if response.status_code >= 400:
                raise ADPError('ADP API 返回 HTTP %s，请检查应用发布状态、AppKey 和调用权限。' % response.status_code)
            response.encoding = 'utf-8'
            if 'text/event-stream' in response.headers.get('Content-Type','').lower():
                for kind, raw in sse_events(response.iter_lines(decode_unicode=True)):
                    if raw.strip()=='[DONE]' or kind=='done':
                        break
                    try:
                        event=json.loads(raw)
                    except ValueError:
                        raise ADPError('ADP 返回了无法解析的流式事件，请检查调用地址与平台状态。') from None
                    if isinstance(event,dict):
                        collector.consume(kind,event)
                    if collector.failure:
                        raise ADPError(safe(collector.failure))
            else:
                try:
                    event=response.json()
                except ValueError:
                    raise ADPError('ADP 未返回预期的 JSON/SSE 数据，请检查调用地址。') from None
                if isinstance(event,dict):
                    collector.consume(event.get('Type','response.completed'),event)
                    # Non-streaming full Record response.
                    if event.get('Role')=='assistant':
                        collector.consume('response.completed',{'Response':event})
                if collector.failure:
                    raise ADPError(safe(collector.failure))
    except requests.RequestException:
        raise ADPError('ADP 网络请求中断或超时。若刚提交筛查，请先查看历次记录确认保存状态，再发起新的筛查。') from None
    if not collector.result:
        raise ADPError('未收到当前请求的工作流结果。请确认 ADP 使用单工作流模式，绑定本工作流，并已发布最新版本。请求编号：'+request_id)
    return collector.result
