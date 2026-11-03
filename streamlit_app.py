"""CMM archive and screening frontend. Run: python -m streamlit run streamlit_app.py"""
import os
import uuid
import streamlit as st
from adp_client import ADPError, call_workflow

st.set_page_config(page_title='CMM 健康档案', page_icon='📋', layout='centered')
st.title('CMM 健康档案')
st.caption('居民档案 · 风险辅助筛查 · 报告查询')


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
                            cmm_revision=0,cmm_session='',cmm_result={})
stage_labels={'init':'准备登录','login':'登录','action':'档案操作','screen':'填写筛查表单',
              'report':'查看报告','finished':'本次处理结束','uncertain':'核对提交状态'}
st.sidebar.caption('当前步骤：'+stage_labels.get(st.session_state.cmm_stage,''))


def invoke(action,**payload):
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
    if st.session_state.cmm_stage=='init' and status!='login_form':
        st.session_state.cmm_stage='login'
    if data.get('session_token'):
        st.session_state.cmm_session=data['session_token']
    if status=='login_form':
        st.session_state.cmm_stage='login'
        st.session_state.cmm_schema=data
        st.session_state.cmm_revision+=1
    elif status=='login_ok':
        st.session_state.cmm_stage='action'
        st.session_state.cmm_menu=data
        st.session_state.cmm_schema=data
        st.session_state.cmm_revision+=1
    elif status=='screen_form':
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
    elif status in ('validation_failed','not_applicable','model_failed','save_failed'):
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
if result.get('message') and result.get('status') not in ('report_ready','chat_answer'):
    if result.get('data',{}).get('emergency'):
        st.error(result['message'])
    elif result.get('ok'):
        st.markdown(result['message'])
    else:
        st.warning(result['message'])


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
        value=st.selectbox(shown_label,options,index=options.index(initial) if initial in options else 0,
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


stage=st.session_state.cmm_stage
if stage in ('login','action','screen'):
    schema=st.session_state.get('cmm_schema',{})
    fields=schema.get('form_fields') if stage=='screen' else schema.get('fields')
    if not fields:
        if stage=='login' and st.button('重新连接'):
            st.session_state.cmm_stage='init'
            st.rerun()
        st.stop()
    st.subheader(schema.get('form_title' if stage=='screen' else 'title') or '请填写')
    if stage=='screen':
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

if st.session_state.get('cmm_report'):
    receipt=st.session_state.get('cmm_receipt',{})
    model=st.session_state.get('cmm_model',{})
    if model:
        cols=st.columns(2)
        percent=model.get('risk_percent')
        cols[0].metric('模型高风险类别概率',str(percent)+'%' if percent is not None else '未返回')
        level={'LOW':'低风险','HIGH':'高风险'}.get(model.get('risk_level'),model.get('risk_level','未返回'))
        cols[1].metric('模型风险分层',level)
    if receipt.get('submitted_at'):
        st.caption('提交时间：'+str(receipt['submitted_at'])+'　记录编号：'+str(receipt.get('record_id','')))
    if receipt.get('model_archived') is True and receipt.get('report_archived') is True:
        st.success('模型结果和报告已保存至居民档案。')
    else:
        st.warning(receipt.get('archive_status') or '报告已生成，请核对本次归档状态。')
    st.markdown(st.session_state.cmm_report)
    st.download_button('下载本次报告',st.session_state.cmm_report,file_name='CMM报告.md',mime='text/markdown')
    for entry in st.session_state.get('cmm_chat',[]):
        with st.chat_message(entry['role']):
            st.markdown(entry['content'])
    question=st.chat_input('针对本次报告提问')
    if question:
        answer=invoke('chat',query=question,patient_context=st.session_state.get('cmm_context',{}),
                      screening_report=st.session_state.cmm_report)
        st.session_state.setdefault('cmm_chat',[]).extend([
            {'role':'user','content':question},{'role':'assistant','content':answer.get('message','')}])
        apply_result(answer)
        st.rerun()

if st.session_state.cmm_stage in ('screen','report','finished','uncertain'):
    if st.button('返回档案操作'):
        menu()
        st.rerun()
