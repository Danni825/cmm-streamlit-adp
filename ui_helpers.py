# -*- coding: utf-8 -*-
"""Presentation helpers. Stored records, model parameters and protocol values stay intact."""
import json
import re
from datetime import datetime, timedelta, timezone

BEIJING = timezone(timedelta(hours=8))
RECORD_ID = re.compile(r'(?<![A-Za-z0-9_])(?:GNB12_[A-Za-z0-9]+_[A-Za-z0-9]{6,}|CMM_[a-fA-F0-9]{12,})(?![A-Za-z0-9_])')
DATE_PATTERN = re.compile(r'\d{4}(?:年\d{1,2}月\d{1,2}日|[-/]\d{1,2}[-/]\d{1,2})[T\s]+\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?')
RESIDENT_FIELDS = frozenset(('age','gender','height','weight','smoking','diabetes','htn','hld','drinking','exercise','sleep','chestpain'))
STAFF_FIELDS = frozenset(('age','gender','temperature','pulse','systolic','diastolic','left_naked_eye','right_naked_eye','heart_rate','hear','exercise','heart_rhythm','smoke','HGB','PLT','Creatinine','Urea','TC','LDL_C','HDL_C','hypertension_final','diabetes_final','dyslipidemia_final','height_cm','waist_cm','weight_kg','glucose_mmolL','triglycerides_mmolL'))
ACTION_LABELS = {'开始新的筛查':'开始健康评估','接着上次资料修改':'继续上次填写','查看历次记录':'查看历史报告','查看完整记录':'按编号查看记录','查看居民列表':'查看居民档案','退出档案':'退出登录','退出管理':'退出登录'}
STATUS_LABELS = {'submitted':'资料已保存','model_ready':'报告待归档','complete':'报告已保存','verified':'已核实','void':'已作废'}


def normalize_role(value):
    value = str(value or '').strip().lower()
    role = {'居民':'resident','管理员':'admin','医务人员':'admin','医务工作者':'admin','administrator':'admin'}.get(value, value)
    return role if role in ('resident','admin') else ''


def display_copy(value):
    """Translate visible labels only; never call this on an outgoing request or stored data."""
    text = str(value or '')
    for old, new in (
        ('CMM 健康档案','心有灵析'), ('CMM健康档案','心有灵析'),
        ('CMM管理员','医务人员'), ('我的CMM健康档案','我的健康档案'),
        ('管理员','医务人员'), ('原CMM历史记录','既往健康记录'),
        ('居民GNB12记录','居家健康评估记录'), ('暂无新的GNB12记录。','暂无居家健康评估记录。'),
        ('居民12项GNB筛查记录','健康评估记录'), ('原始12项填写内容','本次填写信息'),
        ('GNB模型结果','辅助评估结果'), ('GNB风险筛查结果','辅助评估结果'),
        ('LR风险筛查结果','辅助评估结果'), ('CMM表单','健康评估表单'),
        ('原CMM居民列表','既往居民档案'), ('已有GNB记录的居民','居民健康档案'),
    ):
        text = text.replace(old, new)
    text = re.sub(r'[（(]\s*研究验证\s*[）)]', '', text)
    text = text.replace('研究验证', '辅助评估').replace('研究性筛查', '辅助筛查')
    text = re.sub(r'(?<![A-Za-z0-9_])CMM(?=[\u4e00-\u9fff｜|\s])', '', text)
    text = re.sub(r'(?m)^(#{1,6})\s*心脑血管疾病12项筛查信息\s*$', r'\1 心脑血管健康评估', text)
    return text.strip()


def format_datetime(value):
    if not value:
        return '提交时间待核对'
    text = str(value).strip()
    try:
        found = DATE_PATTERN.search(text)
        if not found:
            return '提交时间待核对'
        normalized = re.sub(r'年|月|/', '-', found.group(0)).replace('日', ' ')
        normalized = re.sub(r'\s+', ' ', normalized).strip()
        # JS toLocaleString('zh-CN') uses non-padded slash dates in Beijing time.
        # ISO strings carry their own offset and must be converted exactly once.
        parts = re.fullmatch(r'(\d{4})-(\d{1,2})-(\d{1,2})[T ](\d{1,2})(:.*)', normalized)
        if parts:
            year, month, day, hour, rest = parts.groups()
            normalized = f'{year}-{int(month):02d}-{int(day):02d}T{int(hour):02d}{rest}'
        instant = datetime.fromisoformat(normalized.replace('Z', '+00:00'))
        if instant.tzinfo is not None:
            instant = instant.astimezone(BEIJING)
        return instant.strftime('%Y年%m月%d日 %H:%M')
    except (ValueError, TypeError):
        return '提交时间待核对'


def model_is_resident(model):
    return (str((model or {}).get('model','')).upper() == 'GNB'
            or (model or {}).get('schema_version') == 'CVD_GNB12_INPUT_V1')


def parse_history_text(text, source=''):
    """Compatibility with the deployed v1 service: its history is Markdown, not record objects."""
    text = str(text or '')
    matches = list(RECORD_ID.finditer(text))
    result = []
    for index, match in enumerate(matches):
        record_id = match.group(0)
        line_start = text.rfind('\n', 0, match.start()) + 1
        line_end = text.find('\n', match.end())
        if line_end < 0:
            line_end = len(text)
        previous_end = matches[index-1].end() if index else 0
        next_line = text.rfind('\n', 0, matches[index+1].start()) + 1 if index+1 < len(matches) else len(text)
        end = max(match.end(), min(line_end, matches[index+1].start() if index+1 < len(matches) else len(text)))
        before = text[max(line_start, previous_end):match.start()]
        after = text[match.end():end]
        before_dates = list(DATE_PATTERN.finditer(before))
        found = DATE_PATTERN.search(after) or (before_dates[-1] if before_dates else None)
        # Older institution summaries sometimes place the date on its own line.
        # Never borrow the timestamp from the next record's line.
        if not found and record_id.startswith('CMM_'):
            preceding = text[max(previous_end, line_start-130):line_start].strip()
            dates = list(DATE_PATTERN.finditer(preceding))
            if dates and re.fullmatch(r'[\s*`（()）北京时间:：]*', preceding[dates[-1].end():]):
                found = dates[-1]
        following = text[match.end():max(match.end(), next_line)][:350]
        if not found:
            labeled = re.search(r'提交时间[：:]\s*([^\n]+)', following)
            found = DATE_PATTERN.search(labeled.group(1)) if labeled else None
        state_match = re.search(r'(?<!\w)(complete|submitted|model_ready|verified|void)(?!\w)', after)
        state = state_match.group(0) if state_match else ''
        if not state:
            state = next((key for key, label in STATUS_LABELS.items() if label in after), '')
        report_saved = None
        if re.search(r'报告\s*[：:]\s*已保存|报告已保存', after) or state == 'complete':
            report_saved = True
        elif re.search(r'报告\s*[：:]\s*(?:未保存|未归档)|报告待归档|资料已保存', after) or state in ('submitted', 'model_ready'):
            report_saved = False
        result.append({'record_id':record_id,'submitted_at':found.group(0) if found else '',
                       'status':state, 'report_archived':report_saved,
                       'source':source or ('resident' if record_id.startswith('GNB12_') else 'institution')})
    return result


def history_records(data, message=''):
    structured = data.get('records')
    result = [dict(r) for r in structured if isinstance(r,dict) and isinstance(r.get('record_id'),str)] if isinstance(structured,list) else []
    for text, source in ((data.get('legacy_display_text'), 'institution'),
                         (message, ''), (data.get('display_text'), '')):
        if isinstance(text, str):
            result.extend(parse_history_text(text, source))
    unique = {}
    for row in result:
        existing = unique.setdefault(row['record_id'], {})
        for key, value in row.items():
            if key not in existing or existing[key] is None or existing[key] == '':
                existing[key] = value
    return list(unique.values())


def record_detail(data, message='', record_id='', summary=None):
    if isinstance(data.get('record'),dict):
        record = dict(data['record'])
        record.setdefault('record_id',record_id)
        supplement_record(record, summary)
        return record
    text = str(message or data.get('display_text') or '')
    record = {'record_id':data.get('record_id') or record_id,'submitted_at':data.get('submitted_at',''),
              'raw_form_data':{},'model_result':{},'notes':[],'report':'','display_text':text}
    for key, pattern in (('submitted_at',r'提交时间[：:]\s*([^\n]+)'),('status',r'状态[：:]\s*([^\n]+)')):
        found = re.search(pattern,text)
        if found:
            record[key] = found.group(1).strip()
    for match in re.finditer(r'(?m)^#{1,6}\s*([^\n]+)\n+```(?:json)?\s*\n([\s\S]*?)\n```',text):
        try:
            obj = json.loads(match.group(2))
        except (ValueError,TypeError):
            continue
        if isinstance(obj,dict):
            if '模型' in match.group(1):
                record['model_result'] = obj
            elif any(w in match.group(1) for w in ('填写','表单','输入','资料')):
                record['raw_form_data'] = obj
    found = re.search(r'(?m)^#{1,6}\s*(?:完整|健康管理|健康评估|筛查)?报告\s*\n+([\s\S]*)',text)
    if found:
        report = re.split(r'(?m)^#{1,6}\s*维护记录\s*$',found.group(1))[0].strip()
        if report not in ('报告尚未归档。','报告尚未归档','暂无报告。'):
            record['report'] = report
    else:
        # Preserve an older institution report when the upstream uses a different heading.
        record['report'] = text if text and not record['raw_form_data'] else ''
    supplement_record(record, summary)
    return record


def supplement_record(record, summary):
    """Fill missing metadata only from the matching history row, never another record."""
    if not isinstance(summary, dict) or summary.get('record_id') != record.get('record_id'):
        return
    for key in ('submitted_at', 'status', 'patient_id', 'report_archived', 'source'):
        if (key not in record or record[key] is None or record[key] == '') and summary.get(key) is not None:
            record[key] = summary[key]


def answer_rows(record):
    resident = str(record.get('record_id','')).startswith('GNB12_') or model_is_resident(record.get('model_result'))
    raw = record.get('raw_form_data') or record.get('input_data') or {}
    if not isinstance(raw,dict):
        return []
    common = {'age':'年龄（岁）','gender':'性别','temperature':'体温（℃）','pulse':'脉搏（次/分）',
              'systolic':'收缩压（mmHg）','diastolic':'舒张压（mmHg）','heart_rate':'心率（次/分）',
              'left_naked_eye':'左眼裸眼视力','right_naked_eye':'右眼裸眼视力','hear':'听力','heart_rhythm':'心律',
              'HGB':'血红蛋白（g/L）','PLT':'血小板计数（×10⁹/L）','Creatinine':'肌酐（μmol/L）','Urea':'尿素（mmol/L）',
              'TC':'总胆固醇（mmol/L）','LDL_C':'低密度脂蛋白胆固醇（mmol/L）','HDL_C':'高密度脂蛋白胆固醇（mmol/L）',
              'height_cm':'身高（cm）','waist_cm':'腰围（cm）','weight_kg':'体重（kg）','glucose_mmolL':'血糖（mmol/L）',
              'triglycerides_mmolL':'甘油三酯（mmol/L）','height':'身高（cm）','weight':'体重（kg）',
              'smoking':'吸烟情况','diabetes':'糖尿病或血糖升高情况','htn':'高血压病史','hld':'血脂异常病史',
              'drinking':'饮酒情况','exercise':'定期锻炼' if resident else '运动功能','sleep':'每日睡眠时长','chestpain':'既往胸痛',
              'smoke':'当前吸烟','hypertension_final':'高血压填报','diabetes_final':'糖尿病填报','dyslipidemia_final':'血脂异常填报',
              'acute_chest_symptom':'急性胸部不适','severe_dyspnea':'明显呼吸困难','stroke_warning_sign':'卒中预警症状','consciousness_warning_sign':'意识异常或晕厥'}
    mapping = {'gender':{'1':'男','2':'女'},'smoking':{'1':'目前吸烟','2':'从不吸烟','3':'已戒烟'},
               'drinking':{'1':'目前饮酒','2':'从不饮酒','3':'已戒酒'},'sleep':{'1':'不足6小时','2':'6至8小时','3':'超过8小时'}} if resident else {'gender':{'0':'男','1':'女'},'hear':{'0':'正常','1':'异常'},'exercise':{'0':'正常','1':'异常'},'heart_rhythm':{'0':'正常','1':'异常'}}
    yes_no = ('diabetes','htn','hld','exercise','chestpain') if resident else ('smoke','hypertension_final','diabetes_final','dyslipidemia_final')
    mapping.update({key:{'0':'否','1':'是'} for key in yes_no})
    rows = []
    for key,value in raw.items():
        if key not in common:
            continue
        code = str(int(value)) if isinstance(value,(int,float)) and not isinstance(value,bool) and float(value).is_integer() else str(value)
        shown = '未填写' if value is None or value=='' else mapping.get(key,{}).get(code,str(value))
        rows.append({'项目':common[key],'填写内容':shown})
    return rows
