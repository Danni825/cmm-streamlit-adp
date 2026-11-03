"""Resident GNB12 / administrator LR28 frontend for the paired ADP workflow.

Run: python -m streamlit run streamlit_app.py
"""
import math
import os
import uuid
import streamlit as st
from adp_client import ADPError, call_workflow

st.set_page_config(page_title='CMM 健康档案', page_icon='📋', layout='centered')
st.title('CMM 健康档案')
st.caption('居民档案 · 风险辅助筛查 · 报告查询')


RESIDENT_FIELDS = frozenset((
    'age', 'gender', 'height', 'weight', 'smoking', 'diabetes',
    'htn', 'hld', 'drinking', 'exercise', 'sleep', 'chestpain',
))
ADMIN_MODEL_FIELDS = frozenset((
    'age', 'gender', 'temperature', 'pulse', 'systolic', 'diastolic',
    'left_naked_eye', 'right_naked_eye', 'heart_rate', 'hear', 'exercise',
    'heart_rhythm', 'smoke', 'HGB', 'PLT', 'Creatinine', 'Urea', 'TC',
    'LDL_C', 'HDL_C', 'hypertension_final', 'diabetes_final',
    'dyslipidemia_final', 'height_cm', 'waist_cm', 'weight_kg',
    'glucose_mmolL', 'triglycerides_mmolL',
))


def normalize_role(value):
    text = str(value or '').strip().lower()
    role = {'居民': 'resident', '管理员': 'admin', 'administrator': 'admin'}.get(text, text)
    return role if role in ('resident', 'admin') else ''


def schema_error(schema, role):
    """Check the returned form, without inventing fields or changing its encodings."""
    fields = schema.get('form_fields')
    if not isinstance(fields, list) or not fields:
        return '没有收到筛查表单，请返回档案操作重新获取。'
    names = [f.get('key') or f.get('name') for f in fields if isinstance(f, dict)]
    if len(names) != len(fields) or any(not isinstance(name, str) or not name for name in names):
        return '筛查表单字段格式不完整，请检查ADP返回的表单。'
    if len(set(names)) != len(names):
        return '筛查表单存在重复字段，请检查ADP返回的表单。'
    if role == 'resident' and (len(names) != 12 or set(names) != RESIDENT_FIELDS):
        return ('居民表单与12项定义不一致，实际收到{}项。请查看下方连接诊断信息，'
                '核对工作流版本和身份传递；本提示不能单独证明工作流没有替换。').format(len(names))
    if role == 'admin' and not ADMIN_MODEL_FIELDS.issubset(names):
        return '当前管理员表单缺少原LR模型输入，请检查ADP是否绑定了正确的双角色工作流。'
    return ''


def is_gnb(model):
    return (str(model.get('model') or '').upper() == 'GNB'
            or str(model.get('model_type') or '').lower() in ('gaussiannb', 'gnb')
            or model.get('schema_version') == 'CVD_GNB12_INPUT_V1')


def finite_number(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (ValueError, TypeError):
        return None
    return number if math.isfinite(number) else None


def model_display(model):
    """Display server results; never recompute probabilities or threshold decisions."""
    gnb = is_gnb(model)
    percent = finite_number(model.get('probability_percent') if gnb else model.get('risk_percent'))
    if percent is None:
        probability = finite_number(model.get('probability') if gnb else model.get('risk_probability'))
        if probability is not None:
            percent = probability * 100  # Unit conversion for display only.
    if percent is None and gnb:
        percent = finite_number(model.get('risk_percent'))
    positive = model.get('screen_positive')
    if gnb and isinstance(positive, bool):
        level = '高风险' if positive else '低风险'
    else:
        level = {'LOW': '低风险', 'HIGH': '高风险'}.get(str(model.get('risk_level') or '').upper(), '未返回')
    return {
        'gnb': gnb,
        'probability_label': '模型输出概率' if gnb else '模型高风险类别概率',
        'probability': ('{:.2f}%'.format(percent) if percent is not None else '未返回'),
        'level_label': '本次评估分组' if gnb else '模型风险分层',
        'level': level,
    }


def context_for_chat():
    context = st.session_state.get('cmm_context', {})
    model = st.session_state.get('cmm_model', {})
    if not is_gnb(model) or not isinstance(context, dict):
        return context
    # Preserve all server values and add the meanings of GNB questionnaire codes.
    # In particular GNB gender=1 means male, unlike the original LR encoding.
    context = dict(context)
    answers = {}
    for field in st.session_state.get('cmm_schema', {}).get('form_fields', []):
        name = field.get('key') or field.get('name')
        if name not in context:
            continue
        value = context[name]
        if field.get('type') == 'single_choice':
            labels = {str(o.get('value')): o.get('label') for o in field.get('options', []) if isinstance(o, dict)}
            value = labels.get(str(value), value)
        answers[field.get('label') or name] = value
    context['_questionnaire_answers'] = answers
    context['_screening_model'] = {
        key: model[key] for key in ('model', 'model_version', 'target', 'probability',
                                    'research_screening_threshold', 'screen_positive', 'scope', 'notes')
        if key in model
    }
    return context


def setting(name, default=''):
    try:
        return str(st.secrets.get(name,'') or os.environ.get(name,default))
    except (FileNotFoundError, st.errors.StreamlitSecretNotFoundError):
        return os.environ.get(name,default)


APP_KEY=setting('ADP_APP_KEY').strip()
if not APP_KEY or '填写' in APP_KEY:
    st.info('首次配置：在 .streamlit/secrets.toml 中填写 ADP_APP_KEY。云端部署时填入应用的 Secrets 设置。')
    st.stop()


def reset():
    for key in list(st.session_state):
        if key.startswith(('cmm_','cmmform:')):
            del st.session_state[key]


def menu():
    for key in ('cmm_report','cmm_context','cmm_chat','cmm_receipt','cmm_model'):
        st.session_state.pop(key,None)
    st.session_state.cmm_schema=st.session_state.get('cmm_menu',{})
    st.session_state.cmm_stage='action'
    st.session_state.cmm_revision+=1
    st.session_state.cmm_result={}


if st.sidebar.button('退出当前档案'):
    reset()
    st.rerun()
if 'cmm_user_id' not in st.session_state:
    st.session_state.update(cmm_user_id=uuid.uuid4().hex,cmm_stage='init',
                            cmm_revision=0,cmm_session='',cmm_result={},cmm_role='',cmm_identity_context='')
stage_labels={'init':'准备登录','login':'登录','action':'档案操作','screen':'填写筛查表单',
              'report':'查看报告','finished':'本次处理结束','uncertain':'核对提交状态'}
st.sidebar.caption('当前步骤：'+stage_labels.get(st.session_state.cmm_stage,''))
verified_role = st.session_state.get('cmm_role', '')
if verified_role:
    st.sidebar.caption('当前身份：'+{'resident':'居民','admin':'管理员'}[verified_role])


def invoke(action,**payload):
    if action in ('action', 'screen') and st.session_state.get('cmm_identity_context'):
        payload['identity_context'] = st.session_state.cmm_identity_context
    try:
        with st.spinner('正在生成报告，请稍候…' if action=='screen' else '正在处理，请稍候…'):
            return call_workflow(APP_KEY,st.session_state.cmm_user_id,action,
                                 on_event=lambda event:st.error(event['message']),**payload)
    except ADPError as exc:
        st.session_state.cmm_result={'ok':False,'status':'connection_error','message':str(exc),'data':{}}
        if action=='screen':
            st.session_state.cmm_stage='uncertain'
        elif action=='init':
            st.session_state.cmm_stage='login'
        st.rerun()


def apply_result(result):
    st.session_state.cmm_result=result
    status,data=result['status'],result['data']
    role = normalize_role(data.get('role'))
    if role:
        st.session_state.cmm_role = role
    if st.session_state.cmm_stage=='init' and status!='login_form':
        st.session_state.cmm_stage='login'
    if data.get('session_token'):
        st.session_state.cmm_session=data['session_token']
    if status=='login_form':
        st.session_state.cmm_stage='login'
        st.session_state.cmm_schema=data
        st.session_state.cmm_revision+=1
    elif status=='login_ok':
        st.session_state.cmm_identity_context = data.get('identity_context') or ''
        st.session_state.cmm_stage='action'
        st.session_state.cmm_menu=data
        st.session_state.cmm_schema=data
        st.session_state.cmm_revision+=1
    elif status=='screen_form':
        error = schema_error(data, st.session_state.get('cmm_role', ''))
        if error:
            st.session_state.cmm_stage = 'finished'
            received_fields = data.get('form_fields') or []
            safe_names = [f.get('key') or f.get('name') for f in received_fields if isinstance(f, dict)]
            # Diagnose layout and version only; never show tokens or resident values.
            diagnostic = {'workflow_revision': data.get('workflow_revision') or '响应未标记版本',
                          'confirmed_role': st.session_state.get('cmm_role', '') or '未返回',
                          'response_role': normalize_role(data.get('role')) or '未返回',
                          'field_count': len(received_fields), 'field_keys': safe_names}
            st.session_state.cmm_result = dict(result, ok=False, status='schema_mismatch', message=error,
                                               data={'form_diagnostics': diagnostic})
            return
        st.session_state.cmm_stage='screen'
        st.session_state.cmm_schema=data
        st.session_state.cmm_revision+=1
        for key in ('cmm_report','cmm_context','cmm_chat','cmm_receipt','cmm_model'):
            st.session_state.pop(key,None)
    elif status=='archive_result':
        st.session_state.cmm_stage='action'
        if data.get('fields'):
            st.session_state.cmm_schema=data
            st.session_state.cmm_menu=data
            st.session_state.cmm_revision+=1
    elif status=='report_ready':
        st.session_state.cmm_stage='report'
        st.session_state.cmm_report=data.get('report') or result.get('message','')
        st.session_state.cmm_context=data.get('patient_context',{})
        st.session_state.cmm_receipt=data
        st.session_state.cmm_model=data.get('model_result',{})
        st.session_state.cmm_chat=[]
    elif status in ('validation_failed','not_applicable','model_failed','save_failed','role_unavailable'):
        st.session_state.cmm_stage='finished'
    elif status=='update_required':
        st.session_state.cmm_stage='finished'
        for key in ('cmm_report','cmm_context','cmm_chat','cmm_model','cmm_receipt'):
            st.session_state.pop(key,None)
    elif status=='emergency' and result.get('action')=='screen':
        st.session_state.cmm_stage='finished'


if st.session_state.cmm_stage=='init':
    apply_result(invoke('init'))
    st.rerun()

result=st.session_state.cmm_result
message_area = st.empty()
if result.get('message') and result.get('status') not in ('report_ready','chat_answer'):
    if result.get('data',{}).get('emergency'):
        message_area.error(result['message'])
    elif result.get('ok'):
        message_area.markdown(result['message'])
    else:
        message_area.warning(result['message'])
if result.get('status') == 'schema_mismatch':
    with st.expander('连接诊断信息'):
        st.json(result.get('data', {}).get('form_diagnostics', {}))


def render_field(field, prefix, index):
    name=field.get('key') or field.get('name')
    if not name:
        st.error('表单中有缺少字段标识的项目，请检查档案服务返回的表单。')
        st.stop()
    label=field.get('label') or name
    required=field.get('required') is True
    initial=field.get('initial_value',field.get('default_value',''))
    key=prefix+':'+str(index)+':'+name
    kind=field.get('type','text')
    if kind=='hidden':
        return name,initial if initial is not None else '',required,label
    shown_label=label+(' *' if required else '')
    if kind=='single_choice':
        pairs=[(str(o.get('label',o.get('value',''))),o.get('value',''))
               if isinstance(o,dict) else (str(o),o) for o in field.get('options') or []]
        if not pairs or pairs[0][1]!='':
            pairs.insert(0,('请选择',''))
        options=[p[1] for p in pairs]
        labels={str(p[1]):p[0] for p in pairs}
        initial_index = next((i for i, option in enumerate(options) if str(option) == str(initial)), 0)
        value=st.selectbox(shown_label,options,index=initial_index,
                           format_func=lambda v,labels=labels:labels.get(str(v),str(v)),key=key)
    elif kind in ('text','number','password','textarea'):
        text='' if initial is None else str(initial)
        if kind=='textarea':
            value=st.text_area(shown_label,value=text,key=key)
        else:
            value=st.text_input(shown_label,value=text,placeholder=field.get('placeholder') or None,
                                type='password' if kind=='password' or name=='access_code' else 'default',key=key)
    else:
        st.error('表单字段类型尚未适配：'+str(kind)+'。请根据档案服务的字段定义补充对应控件。')
        st.stop()
    return name,value,required,label


def render_form(stage):
    schema=st.session_state.get('cmm_schema',{})
    fields=schema.get('form_fields') if stage=='screen' else schema.get('fields')
    if not fields:
        if stage=='login' and st.button('重新连接'):
            st.session_state.cmm_stage='init'
            st.rerun()
        st.stop()
    st.subheader(schema.get('form_title' if stage=='screen' else 'title') or '请填写')
    if stage=='screen':
        role = st.session_state.get('cmm_role', '')
        if role == 'resident':
            st.caption('居民筛查：请完成以下12项信息，带 * 的项目为必填项。')
        elif role == 'admin':
            st.caption('管理员筛查：保留原28项模型输入及急症问题，请按提示填写数值和单位。')
        else:
            st.caption('请按表单提示填写数值和单位，带 * 的项目为必填项。')
    prefix='cmmform:'+str(st.session_state.cmm_revision)
    with st.form(prefix):
        values,missing={},[]
        columns=st.columns(2) if stage=='screen' else None
        for index,field in enumerate(fields):
            if columns:
                with columns[index%2]:
                    name,value,required,label=render_field(field,prefix,index)
            else:
                name,value,required,label=render_field(field,prefix,index)
            values[name]=value
            if required and (value is None or value==''):
                missing.append(label)
        submitted=st.form_submit_button('提交筛查并生成报告' if stage=='screen' else '提交')
    if submitted:
        if missing:
            st.warning('请填写：'+'、'.join(missing))
        else:
            args={'form_data':values}
            if stage!='login':
                args['session_token']=st.session_state.cmm_session
            if stage=='screen':
                ticket=schema.get('record_ticket','')
                if not ticket:
                    st.error('本次表单缺少提交凭证，请返回档案操作重新获取筛查表单。')
                    st.stop()
                args['record_ticket']=ticket
            apply_result(invoke(stage,**args))
            st.rerun()


form_area = st.empty()
stage = st.session_state.cmm_stage
if stage in ('login', 'action', 'screen'):
    with form_area.container():
        render_form(stage)
else:
    form_area.empty()


def render_report():
    receipt=st.session_state.get('cmm_receipt',{})
    model=st.session_state.get('cmm_model',{})
    if model:
        display = model_display(model)
        st.caption('本次模型：GNB · 12项居民信息' if display['gnb'] else '本次模型：LR · 28项模型输入')
        cols=st.columns(2)
        cols[0].metric(display['probability_label'], display['probability'])
        cols[1].metric(display['level_label'], display['level'])
        if display['gnb']:
            st.caption('本次模型用于识别问卷定义的当前患病状态，不用于预测将来是否发病。结果不能替代医生诊断。')
    if receipt.get('submitted_at'):
        st.caption('提交时间：'+str(receipt['submitted_at'])+'　记录编号：'+str(receipt.get('record_id','')))
    if receipt.get('model_archived') is True and receipt.get('report_archived') is True:
        st.success('模型结果和报告已保存至居民档案。')
    else:
        st.warning(receipt.get('archive_status') or '报告已生成，请核对本次归档状态。')
    st.markdown(st.session_state.cmm_report)
    filename = 'GNB12居民筛查报告.md' if is_gnb(model) else 'CMM_LR筛查报告.md'
    st.download_button('下载本次报告',st.session_state.cmm_report,file_name=filename,mime='text/markdown')
    for entry in st.session_state.get('cmm_chat',[]):
        with st.chat_message(entry['role']):
            st.markdown(entry['content'])
    question=st.chat_input('针对本次报告提问')
    if question:
        answer=invoke('chat',query=question,patient_context=context_for_chat(),
                      screening_report=st.session_state.cmm_report)
        st.session_state.setdefault('cmm_chat',[]).extend([
            {'role':'user','content':question},{'role':'assistant','content':answer.get('message','')}])
        apply_result(answer)
        st.rerun()


report_area = st.empty()
if st.session_state.get('cmm_report'):
    with report_area.container():
        render_report()
else:
    report_area.empty()


if st.session_state.cmm_stage in ('screen','report','finished','uncertain'):
    if st.button('返回档案操作'):
        menu()
        st.rerun()
