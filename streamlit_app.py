# -*- coding: utf-8 -*-
"""心有灵析：居民与医务人员协同健康服务。Internal role/action values retain API compatibility."""
import html
import os
import re
import uuid
from pathlib import Path

import streamlit as st
from adp_client import ADPError, call_workflow
from ui_helpers import (ACTION_LABELS, RESIDENT_FIELDS, STAFF_FIELDS, STATUS_LABELS,
                        answer_rows, display_copy, format_datetime, history_records,
                        model_is_resident, normalize_role, record_detail)

st.set_page_config(page_title='心有灵析 · 心脑血管健康管理', page_icon='🌿', layout='wide', initial_sidebar_state='collapsed')
st.markdown('<style>'+Path(__file__).with_name('styles.css').read_text(encoding='utf-8')+'</style>', unsafe_allow_html=True)


def setting(name, default=''):
    try:
        return str(st.secrets.get(name, '') or os.environ.get(name, default))
    except (FileNotFoundError, st.errors.StreamlitSecretNotFoundError):
        return os.environ.get(name, default)


def reset():
    for key in list(st.session_state):
        if key.startswith(('cmm_', 'cmmform:')):
            del st.session_state[key]


if st.session_state.get('cmm_ui_version') != '3.3':
    reset()
if 'cmm_user_id' not in st.session_state:
    st.session_state.update(cmm_user_id=uuid.uuid4().hex, cmm_stage='init', cmm_revision=0,
                            cmm_session='', cmm_identity_context='', cmm_role='', cmm_result={},
                            cmm_patient_id='', cmm_selected_phone='', cmm_menu={}, cmm_schema={})
st.session_state.cmm_ui_version = '3.3'

st.markdown('<div class="brand"><div class="brand-name">心有灵析</div><div class="brand-sub">心脑血管健康管理 · 居民与医务人员协同服务</div></div>', unsafe_allow_html=True)

APP_KEY = setting('ADP_APP_KEY').strip()
if not APP_KEY or '填写' in APP_KEY:
    st.info('服务尚未连接，请联系平台维护人员完成配置。')
    st.stop()


def heading(title, description=''):
    st.markdown('<div class="section-head"><h2>'+html.escape(title)+'</h2><p>'+html.escape(description)+'</p></div>', unsafe_allow_html=True)


def home():
    for key in ('cmm_report', 'cmm_context', 'cmm_chat', 'cmm_receipt', 'cmm_model', 'cmm_detail', 'cmm_detail_phone'):
        st.session_state.pop(key, None)
    st.session_state.cmm_result = {}
    st.session_state.cmm_stage = 'action' if st.session_state.get('cmm_session') and st.session_state.get('cmm_role') else 'login'


def remember_patient(phone):
    """Store the resident separately from widget state, which Streamlit cleans up."""
    phone = str(phone or '').strip()
    valid = phone if re.fullmatch(r'1\d{10}', phone) else ''
    if valid != st.session_state.get('cmm_selected_phone', ''):
        for key in ('cmm_history', 'cmm_history_meta', 'cmm_history_phone', 'cmm_detail',
                    'cmm_detail_phone', 'cmm_open_record', 'cmm_report', 'cmm_context',
                    'cmm_chat', 'cmm_receipt', 'cmm_model', 'cmm_request_phone'):
            st.session_state.pop(key, None)
        st.session_state.cmm_result = {}
    st.session_state.cmm_selected_phone = valid


def staff_phone_changed():
    remember_patient(st.session_state.get('cmm_staff_phone', ''))


def current_patient_phone():
    stage = st.session_state.cmm_stage
    if stage == 'action':
        # An explicitly cleared/invalid input must never reuse a previous resident.
        return str(st.session_state.get('cmm_staff_phone', '')).strip()
    key = {'history':'cmm_history_phone', 'detail':'cmm_detail_phone'}.get(stage)
    return str(st.session_state.get(key, '') if key else st.session_state.get('cmm_selected_phone', '')).strip()


def schema_error(schema, role):
    fields = schema.get('form_fields')
    if not isinstance(fields, list) or not fields:
        return '没有收到健康评估表单，请返回重新获取。'
    names = [f.get('key') or f.get('name') for f in fields if isinstance(f, dict)]
    if len(names) != len(fields) or any(not isinstance(k, str) or not k for k in names) or len(set(names)) != len(names):
        return '健康评估表单暂时无法使用，请返回重新获取或联系服务人员。'
    if role == 'resident' and (len(names) != 12 or set(names) != RESIDENT_FIELDS):
        return '当前居民表单与服务配置不一致，请返回重新获取或联系服务人员。'
    if role == 'admin' and not STAFF_FIELDS.issubset(names):
        return '当前医务人员表单不完整，请返回重新获取或联系平台维护人员。'
    return ''


def invoke(action, **payload):
    if action in ('action', 'screen') and st.session_state.get('cmm_identity_context'):
        payload['identity_context'] = st.session_state.cmm_identity_context
    try:
        text = '正在整理本次健康报告，请稍候…' if action == 'screen' else '正在读取，请稍候…'
        with st.spinner(text):
            return call_workflow(APP_KEY, st.session_state.cmm_user_id, action,
                                 on_event=lambda event: st.error(display_copy(event.get('message'))), **payload)
    except ADPError as exc:
        # Do not expose platform URLs or secret configuration in the resident's error notice.
        message = re.sub(r'https?://\S+', '服务接口', str(exc))
        if 'ADP 错误' in message:
            message = '本次服务未完成，请稍后重试。若刚提交评估，请先查看历史记录确认保存状态。'
        return {'ok': False, 'action': action, 'status': 'connection_error', 'message': message, 'data': {}}


def apply_result(result):
    st.session_state.cmm_result = result
    data = result.get('data') or {}
    status = result.get('status', '')
    if not result.get('ok'):
        if result.get('action') == 'screen' and status == 'connection_error':
            st.session_state.cmm_stage = 'uncertain'
        elif st.session_state.cmm_stage == 'init':
            st.session_state.cmm_stage = 'login'
        elif status in ('validation_failed','not_applicable','model_failed','save_failed','role_unavailable','update_required'):
            st.session_state.cmm_stage = 'finished'
        return
    role = normalize_role(data.get('role'))
    if role:
        st.session_state.cmm_role = role
    if data.get('session_token'):
        st.session_state.cmm_session = data['session_token']
    if data.get('patient_id'):
        st.session_state.cmm_patient_id = data['patient_id']
    if status == 'login_form':
        st.session_state.cmm_stage = 'login'
        st.session_state.cmm_schema = data
    elif status == 'login_ok':
        st.session_state.cmm_identity_context = data.get('identity_context') or ''
        st.session_state.cmm_menu = data
        st.session_state.cmm_schema = data
        st.session_state.cmm_stage = 'action'
    elif status == 'screen_form':
        error = schema_error(data, st.session_state.cmm_role)
        if error:
            st.session_state.cmm_stage = 'finished'
            st.session_state.cmm_result = dict(result, ok=False, status='schema_mismatch', message=error)
            return
        st.session_state.cmm_stage = 'screen'
        st.session_state.cmm_schema = data
        st.session_state.cmm_revision += 1
        for key in ('cmm_report','cmm_context','cmm_chat','cmm_receipt','cmm_model'):
            st.session_state.pop(key, None)
    elif status == 'archive_result':
        if data.get('fields'):
            st.session_state.cmm_menu.update(fields=data['fields'])
        command = st.session_state.get('cmm_last_command', '')
        if command == '查看历次记录' or data.get('view_type') == 'history':
            st.session_state.cmm_stage = 'history'
            st.session_state.cmm_history = history_records(data, result.get('message', ''))
            st.session_state.cmm_history_meta = data
            st.session_state.cmm_history_phone = st.session_state.get('cmm_request_phone', '')
        elif command == '查看完整记录' or data.get('view_type') == 'record':
            st.session_state.cmm_stage = 'detail'
            record_id = st.session_state.get('cmm_open_record', '')
            summary = next((row for row in st.session_state.get('cmm_history', []) if row.get('record_id') == record_id), None)
            st.session_state.cmm_detail = record_detail(data, result.get('message',''), record_id, summary=summary)
            st.session_state.cmm_detail_phone = st.session_state.get('cmm_request_phone', '')
        elif command == '查看居民列表':
            st.session_state.cmm_stage = 'patients'
            st.session_state.cmm_patients = data
        elif command in ('退出档案','退出管理','退出'):
            reset()
        else:
            st.session_state.cmm_stage = 'action'
    elif status == 'report_ready':
        st.session_state.cmm_stage = 'report'
        st.session_state.cmm_report = data.get('report') or result.get('message','')
        st.session_state.cmm_context = data.get('patient_context') or {}
        st.session_state.cmm_receipt = data
        st.session_state.cmm_model = data.get('model_result') or {}
        st.session_state.cmm_chat = []
    elif status == 'emergency' and result.get('action') == 'screen':
        st.session_state.cmm_stage = 'finished'


def do_action(command, **values):
    form = dict(values, action=command)
    if st.session_state.cmm_role == 'admin':
        phone = str(form['phone'] if 'phone' in form else current_patient_phone()).strip()
        if command not in ('查看居民列表','退出档案','退出管理','退出') and not re.fullmatch(r'1\d{10}', phone):
            st.warning('请先填写要服务的居民11位手机号。')
            return False
        if re.fullmatch(r'1\d{10}', phone):
            remember_patient(phone)
            form['phone'] = phone
        st.session_state.cmm_request_phone = phone
    st.session_state.cmm_last_command = command
    if command == '查看完整记录':
        st.session_state.cmm_open_record = str(form.get('record_id') or '')
    apply_result(invoke('action', session_token=st.session_state.cmm_session, form_data=form))
    st.rerun()


def render_field(field, prefix, index):
    name = field.get('key') or field.get('name')
    if not name:
        st.error('表单项目暂时无法读取，请联系服务人员。')
        st.stop()
    label = display_copy(field.get('label') or name)
    required = field.get('required') is True
    initial = field.get('initial_value', field.get('default_value',''))
    key = prefix+':'+str(index)+':'+name
    kind = field.get('type','text')
    if kind == 'hidden':
        return name, initial if initial is not None else '', required, label
    shown = label+(' *' if required else '')
    if kind == 'single_choice':
        pairs = [(str(o.get('label',o.get('value',''))),o.get('value','')) if isinstance(o,dict) else (str(o),o) for o in field.get('options') or []]
        if not pairs or pairs[0][1] != '':
            pairs.insert(0,('请选择',''))
        options = [p[1] for p in pairs]
        labels = {str(v):display_copy(ACTION_LABELS.get(v, k)) for k,v in pairs}
        initial_index = next((i for i, option in enumerate(options) if str(option)==str(initial)), 0)
        value = st.selectbox(shown, options, index=initial_index, format_func=lambda v: labels.get(str(v),display_copy(v)), key=key)
    elif kind in ('text','number','password','textarea'):
        text = '' if initial is None else str(initial)
        if kind == 'textarea':
            value = st.text_area(shown, value=text, key=key)
        else:
            value = st.text_input(shown, value=text, placeholder=display_copy(field.get('placeholder')) or None,
                                  type='password' if kind=='password' or name=='access_code' else 'default', key=key)
    else:
        st.error('这项信息暂时无法填写，请联系服务人员。')
        st.stop()
    return name, value, required, label


def render_login():
    left, right = st.columns([1,1], gap='large')
    with left:
        st.markdown('<div class="eyebrow">让健康管理有迹可循</div><div class="intro-title">每一次了解，<br>都是持续守护的开始。</div><div class="intro-text">从居家填写到专业服务，连接您的健康信息、评估报告与日常关怀。</div><div class="service-point"><b>在家，了解自己的健康重点</b><span>填写日常健康信息，获得清楚的评估说明。</span></div><div class="service-point"><b>在社区，让服务接得上</b><span>医务人员结合资料开展健康管理，查阅历次记录。</span></div>', unsafe_allow_html=True)
    with right:
        heading('欢迎使用心有灵析', '请选择服务身份后进入。')
        role = st.radio('使用身份', ['居民','管理员'], horizontal=True,
                        format_func=lambda v: '医务人员' if v=='管理员' else v, key='cmm_login_role')
        with st.form('cmmform:login'):
            if role == '居民':
                phone = st.text_input('居民手机号', placeholder='请输入11位手机号', max_chars=11)
                code = ''
                st.caption('手机号用于查找本人健康档案。请确认填写正确。')
            else:
                phone = ''
                code = st.text_input('医务人员接入码', type='password', placeholder='请输入所在机构提供的接入码')
                st.caption('进入后可按居民手机号查阅资料、填写评估及维护记录。')
            submitted = st.form_submit_button('进入健康服务', type='primary', width='stretch')
        if submitted:
            if role == '居民' and not re.fullmatch(r'1\d{10}', phone.strip()):
                st.warning('请填写正确的11位居民手机号。')
            elif role == '管理员' and not code.strip():
                st.warning('请填写医务人员接入码。')
            else:
                # The legacy service authenticates this original value; display names are separate.
                apply_result(invoke('login', form_data={'role':role,'phone':phone.strip(),'access_code':code.strip()}))
                st.rerun()


def render_action():
    staff = st.session_state.cmm_role == 'admin'
    heading('居民健康服务' if staff else '我的健康服务',
            '选择居民后开展健康评估、报告查询和档案维护。' if staff else '把每次评估与报告留在这里，方便后续查看和健康沟通。')
    if staff:
        if 'cmm_staff_phone' not in st.session_state:
            st.session_state.cmm_staff_phone = st.session_state.get('cmm_selected_phone', '')
        st.text_input('当前服务居民手机号', placeholder='请输入11位居民手机号', max_chars=11,
                      key='cmm_staff_phone', on_change=staff_phone_changed)
    columns = st.columns(3)
    for column, label, command, intro in zip(columns,
            ['开始健康评估','查看历史报告','继续上次填写'],
            ['开始新的筛查','查看历次记录','接着上次资料修改'],
            ['填写本次健康信息','查看已保存的评估与报告','调取最近一次填写信息']):
        with column:
            with st.container(border=True):
                st.markdown('**'+label+'**')
                st.caption(intro)
                if st.button('进入', key='cmm_quick_'+command, type='primary' if command=='开始新的筛查' else 'secondary', width='stretch'):
                    do_action(command)
    if staff and st.button('查看居民档案', width='stretch'):
        do_action('查看居民列表')
    with st.expander('按编号查询与档案操作'):
        fields = [f for f in st.session_state.cmm_menu.get('fields') or [] if isinstance(f,dict)]
        if not fields:
            fields = [{'key':'record_id','label':'记录编号','type':'text'}]
        with st.form('cmmform:archive:'+str(st.session_state.cmm_revision)):
            values = {}
            for index, field in enumerate(fields):
                name = field.get('key') or field.get('name')
                if name in ('phone','resident_phone','patient_phone'):
                    continue
                name,value,_,_ = render_field(field, 'cmmform:archive', index)
                values[name] = value
            submitted = st.form_submit_button('执行所选操作', width='stretch')
        if submitted:
            command = str(values.pop('action','查看完整记录') or '')
            if not command or command == '请选择':
                st.warning('请先选择操作。')
            elif command == '查看完整记录' and not str(values.get('record_id') or '').strip():
                st.warning('请填写记录编号，或在历史报告中直接选择记录。')
            else:
                do_action(command, **values)


def render_screen():
    schema = st.session_state.cmm_schema
    staff = st.session_state.cmm_role == 'admin'
    heading('心脑血管健康评估', '请结合本次体检资料填写，留意各项单位。' if staff else '请按实际情况填写，带 * 的项目为必填项。')
    st.markdown('<div class="notice">填写内容将与本次健康报告一起保存，便于后续查阅。评估用于健康管理参考，不能替代医务人员诊断。</div>', unsafe_allow_html=True)
    prefix = 'cmmform:screen:'+str(st.session_state.cmm_revision)
    with st.form(prefix):
        values, missing = {}, []
        fields = schema.get('form_fields') or []
        for start in range(0, len(fields), 2):
            columns = st.columns(2)
            for offset, field in enumerate(fields[start:start+2]):
                with columns[offset]:
                    name,value,required,label = render_field(field, prefix, start+offset)
                values[name] = value
                if required and (value is None or value==''):
                    missing.append(label)
        submitted = st.form_submit_button('生成健康报告', type='primary', width='stretch')
    if submitted:
        if missing:
            st.warning('请填写：'+'、'.join(missing))
        elif not schema.get('record_ticket'):
            st.error('本次表单已失效，请返回重新开始评估。')
        else:
            apply_result(invoke('screen', form_data=values, session_token=st.session_state.cmm_session, record_ticket=schema['record_ticket']))
            st.rerun()


def render_history():
    heading('历史评估与报告', '选择一条记录查看本次填写信息与已保存的完整报告。时间均以北京时间显示。')
    records = st.session_state.get('cmm_history', [])
    meta = st.session_state.get('cmm_history_meta') or {}
    if st.button('刷新记录', width='content'):
        do_action('查看历次记录')
    if meta.get('legacy_available') is False or '历史服务暂时不可用' in str(meta.get('display_text','')):
        st.warning('部分较早记录暂时无法读取，当前可用记录仍可查看。请稍后刷新。')
    if not records:
        st.info('暂未找到可查看的评估记录。完成并保存健康评估后，可在这里查看。')
        return
    st.caption('当前显示 '+str(len(records))+' 条记录。')
    for row in records:
        record_id = row['record_id']
        state = row.get('status') or ''
        status = STATUS_LABELS.get(state, '报告已保存' if row.get('report_archived') is True else '可查看记录')
        badge = 'badge-void' if state=='void' else ('badge-pending' if state in ('submitted','model_ready') else '')
        kind = '居家健康评估' if record_id.startswith('GNB12_') else '机构健康评估'
        with st.container(border=True, key='record_'+record_id):
            st.markdown('<div class="record-meta"><div class="record-date">'+html.escape(format_datetime(row.get('submitted_at')))+'</div><span class="badge '+badge+'">'+html.escape(status)+'</span></div><div class="record-kind">'+kind+'</div><div class="record-id">记录编号：'+html.escape(record_id)+'</div>', unsafe_allow_html=True)
            if st.button('查看报告' if row.get('report_archived') is True else '查看详情', key='cmm_open_'+record_id, width='stretch'):
                do_action('查看完整记录', record_id=record_id)
    if meta.get('history_truncated'):
        st.caption('当前为最近100条居家记录。更早记录请使用已知编号查询。')


def show_record(record, current=False):
    heading('本次健康报告' if current else '健康记录详情', format_datetime(record.get('submitted_at'))+' · 北京时间')
    if record.get('status') == 'void':
        st.warning('这条记录已作废，请结合后续有效记录开展健康管理。')
    if record.get('record_id'):
        st.caption('记录编号：'+str(record['record_id']))
    report = str(record.get('report') or '').strip()
    report_tab, answers_tab = st.tabs(['健康报告', '本次填写信息'])
    with report_tab:
        if report:
            if current:
                if record.get('report_archived') is True:
                    st.success('报告已保存，可在历史评估与报告中再次查看。')
                else:
                    st.warning('报告已生成，保存状态尚未确认。请到历史记录核对后再开始新的评估。')
            st.markdown(display_copy(report))
            st.caption('本次评估依据填写信息提供健康管理参考，不代表疾病诊断或未来发病概率。')
            st.download_button('下载健康报告', display_copy(report), file_name='心有灵析_健康报告.md', mime='text/markdown', key='cmm_download_'+str(record.get('record_id') or 'current'))
        else:
            st.info('这条记录的资料已保存，完整报告尚未归档。可以在“本次填写信息”中查看已保存的内容。')
    with answers_tab:
        rows = answer_rows(record)
        if rows:
            st.dataframe(rows, hide_index=True, width='stretch')
        else:
            st.info('这条既往记录没有单独返回填写明细，请查阅健康报告中的资料摘要。')
    notes = record.get('notes') or []
    if notes:
        with st.expander('记录维护说明'):
            for note in notes:
                if isinstance(note,dict):
                    st.caption(format_datetime(note.get('at')))
                    st.write(display_copy(note.get('text')))


def context_for_chat():
    context = st.session_state.get('cmm_context') or {}
    model = st.session_state.get('cmm_model') or {}
    if not model_is_resident(model) or not isinstance(context,dict):
        return context
    context = dict(context)
    answers = {}
    for field in st.session_state.cmm_schema.get('form_fields') or []:
        name = field.get('key') or field.get('name')
        if name not in context:
            continue
        value = context[name]
        if field.get('type') == 'single_choice':
            labels = {str(o.get('value')):o.get('label') for o in field.get('options') or [] if isinstance(o,dict)}
            value = labels.get(str(value),value)
        answers[field.get('label') or name] = value
    context['_questionnaire_answers'] = answers
    context['_screening_model'] = {k:model[k] for k in ('model','model_version','target','probability','research_screening_threshold','screen_positive','scope','notes') if k in model}
    return context


def render_current_report():
    receipt = st.session_state.get('cmm_receipt') or {}
    record = dict(receipt, report=st.session_state.get('cmm_report',''), model_result=st.session_state.get('cmm_model') or {}, raw_form_data=st.session_state.get('cmm_context') or {})
    show_record(record, current=True)
    for item in st.session_state.get('cmm_chat') or []:
        with st.chat_message(item['role']):
            st.markdown(display_copy(item['content']))
    question = st.chat_input('对这份报告还有疑问？在这里提问')
    if question:
        answer = invoke('chat', query=question, patient_context=context_for_chat(), screening_report=st.session_state.cmm_report)
        if answer.get('ok'):
            st.session_state.setdefault('cmm_chat',[]).extend([{'role':'user','content':question},{'role':'assistant','content':answer.get('message','')}])
        st.session_state.cmm_result = answer
        st.rerun()


def select_patient(phone):
    remember_patient(phone)
    st.session_state.cmm_staff_phone = phone
    home()


def render_patients():
    heading('居民档案', '选择居民后，可开展健康评估或查询历史报告。')
    data = st.session_state.get('cmm_patients') or {}
    patients = data.get('patients') or []
    if not patients:
        text = str(data.get('display_text') or '')
        patients = [{'patient_id':p} for p in dict.fromkeys(re.findall(r'BJ1\d{10}',text))]
    if not patients:
        st.info('暂未找到居民档案。可以返回服务首页，按居民手机号查询。')
    for patient in patients:
        patient_id = str(patient.get('patient_id') or '')
        phone = patient_id[2:] if re.fullmatch(r'BJ1\d{10}',patient_id) else ''
        if not phone:
            continue
        with st.container(border=True):
            st.write('居民手机号：'+phone)
            st.button('进入居民档案', key='cmm_patient_'+patient_id, on_click=select_patient, args=(phone,), width='stretch')


if st.session_state.cmm_stage == 'init':
    apply_result(invoke('init'))
    st.rerun()

stage = st.session_state.cmm_stage
navigation = st.sidebar.empty()
if st.session_state.cmm_role and stage not in ('init','login'):
    with navigation.container():
        st.subheader('心有灵析')
        st.caption('当前身份：'+('医务人员' if st.session_state.cmm_role=='admin' else '居民'))
        if st.session_state.cmm_patient_id and st.session_state.cmm_role=='resident':
            st.caption('档案编号：'+st.session_state.cmm_patient_id)
        st.button('健康服务首页', key='cmm_nav_home', on_click=home, width='stretch')
        st.button('退出登录', key='cmm_nav_logout', on_click=reset, width='stretch')
    if stage != 'action' and st.button('返回健康服务', key='cmm_return_top'):
        home()
        st.rerun()
    if st.session_state.cmm_role == 'admin' and stage in ('history','detail','screen','report','uncertain'):
        phone = current_patient_phone()
        if phone:
            st.caption('当前服务居民手机号：'+phone)
else:
    navigation.empty()

result = st.session_state.cmm_result
if not result.get('ok', True) and result.get('message'):
    st.warning(display_copy(result['message']))
elif result.get('status') == 'emergency':
    st.error(display_copy(result.get('message')))
elif stage == 'action' and result.get('status') == 'archive_result' and result.get('message'):
    st.success(display_copy(result['message']))

form_area = st.empty()
view_area = st.empty()
if stage in ('login','action','screen'):
    view_area.empty()
    with form_area.container():
        if stage == 'login':
            render_login()
        elif stage == 'action':
            render_action()
        else:
            render_screen()
else:
    form_area.empty()
    with view_area.container():
        if stage == 'history':
            render_history()
        elif stage == 'detail':
            show_record(st.session_state.get('cmm_detail') or {})
            if st.button('返回历史报告'):
                do_action('查看历次记录')
        elif stage == 'report':
            render_current_report()
        elif stage == 'patients':
            render_patients()
        elif stage == 'uncertain':
            st.info('本次连接中断。为避免重复提交，请先查看历史记录，确认这次资料与报告是否已经保存。')
            if st.button('核对历史记录', type='primary'):
                do_action('查看历次记录')
        elif stage == 'finished':
            st.info('请查看上方提示，处理后返回健康服务首页继续。')

st.markdown('<div class="footer">心有灵析 · “析”心守护<br>连接居家健康与专业服务</div>', unsafe_allow_html=True)
