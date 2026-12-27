"""A human-readable cue sheet and a map from the spoken claim to what the audience sees."""
from pathlib import Path
import re,math
from difflib import SequenceMatcher
from deck import norm,ensure,save
from evidence import numeric_fields

def seconds(text):
    terms=re.findall(r'[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*',text)
    chars=len(re.findall(r'[\u3400-\u9fff]',text))
    return round(60*(len(terms)/135+chars/230),1)

def evidence_path(p):
    """Return source indices, not more copies of paper text. Short passages take precedence."""
    refs=p['sources']
    if p.get('core_indices'):return [i+1 for i in p['core_indices']]
    tables=[i+1 for i,a in enumerate(refs) if 'columns' in a or 'display_row' in a]
    if tables:return tables
    pictures={o.get('page') or o.get('origin',{}).get('page') for o in p['items'] if o['kind'] in ('paper_figure','image')}
    if pictures:
        return [i+1 for i,a in enumerate(refs) if a['page'] in pictures]
    return list(range(1,len(refs)+1))

def verify_lines(p,slide,*,preview_only=False):
    """Check the declared direction of data travel again on the *saved* cell strings."""
    from podium import bind_rows
    from reading import check_setup
    from projection import range_passages
    faults=check_setup(p,slide)+range_passages(p)
    actual=[s['table'] for s in slide['shapes'] if 'table' in s]
    if any('display_row' in r for r in p['sources']):
        if len(actual)!=1:return ['bind a single native matrix']
        faults.extend(bind_rows(actual[0],p['sources'])['issues'])
        if any('printed_labels' in r for r in p['sources']):
            from podium import check_printed
            faults.extend(check_printed(p['sources'],p['items'],None if preview_only else slide['shapes']))
    if len(actual)!=1:
        if p.get('cell_fields'):faults.append('cell fields require one native table')
        return faults
    cells=actual[0]
    from table_voice import verify
    faults.extend(verify(p,slide,cells))
    for obj in p['items']:
        if obj.get('difference'):
            from table_voice import audit_difference
            faults.extend(audit_difference(cells,obj['difference']))
    for ref in p['sources']:
        if not ref.get('columns'):continue
        fields=numeric_fields(ref['quote'][len(ref['row']):])
        for c in ref['columns']:
            label=c['metric']+(' ('+c['unit']+')' if c['unit'] else '')
            if label not in cells[0]:continue
            col=cells[0].index(label)
            for r in cells[1:]:
                if r[0]!=ref['label']:continue
                expected=fields[c['index']-1]
                if norm(r[col]).replace('−','-')!=norm(expected).replace('−','-'):
                    faults.append([r[0],label,r[col],expected,ref['page']])
    return faults

def medium(p):
    return next((i['kind'] for i in p['items'] if i['kind']!='text'),'text')

def entry(p):
    obj=next((i for i in p['items'] if i['kind']!='text'),{})
    evidence=dict(kind=medium(p),source_indices=evidence_path(p))
    if p.get('setup_note'):evidence['conditions']=p['setup_note']
    cmp=p.get('comparison',{})
    if cmp.get('pin'):
        evidence['spoken_pair']=dict(source=cmp['source'],metric=cmp['metric'],unit=cmp['unit'],scope=cmp['scope'],
            readout=cmp['cells'][cmp['pin']-1])
    if obj.get('kind')=='paper_figure':
        from projector import image_scale
        if obj.get('equation_number'):evidence['equation_number']=obj['equation_number']
        if image_scale(obj):evidence['projection']=image_scale(obj)
        evidence.update(figure=obj['figure_id'],page=obj['page'],clip_pt=obj['clip_pt'],
                        required_labels=obj['retain'],visual_labels=obj.get('visual_labels'),caption_key=obj['condition'])
    panels=[o for o in p['items'] if o.get('kind') in ('paper_figure','image')]
    if len(panels)>1 or panels and obj.get('kind')=='table':
        evidence['panels']=[{k:o[k] for k in ('kind','origin','figure_id','page','clip_pt','retain','reading',
                    'visual_labels','condition','caption_address') if k in o} for o in panels]
    if obj.get('kind')=='image':evidence.update(origin=obj.get('origin',{}))
    if obj.get('ranges'):
        evidence['interval_plot']=obj['ranges']
    if obj.get('kind')=='table':
        from subset import scan
        checked=scan(p)
        if checked:evidence['partial_row_review']=checked
        rows=obj['rows']
        st=obj.get('table_style',{})
        evidence['highlight']=[dict(row=rows[i][0],column=rows[0][j],value=rows[i][j]) for i,j in st.get('focus',[])]
        evidence['highlighted_rows']=[rows[i][0] for i in st.get('highlight',[]) if 0<i<len(rows)]
        from table_voice import outline
        evidence['native_table']=outline(rows,st.get('focus',[]))
        if obj.get('difference'):evidence['difference']=obj['difference']
        if p.get('cell_fields'):evidence['linked_readings']=p['cell_fields']['reads']
        if (p.get('cell_fields') or {}).get('trial_sources'):
            evidence['trial_sources']=p['cell_fields']['trial_sources']
    return dict(role=p.get('role',''),cue=p.get('speech',p['notes']),qa=p.get('qa'),credit=p.get('locator'),
                evidence=evidence,estimated_speech_s=seconds(p.get('speech',p['notes'])))

def sync_issues(p):
    """Checkable faults from manual edits. Keep a partial draft even if these block the final export."""
    from meaning import point_record
    point=point_record(p)
    if point and point.get('error'):
        yield '主张与本页正文和主讲均不匹配。核对 point、讲稿和载入的稿件版本。'
    text=' '.join(o.get('text','') for o in p['items'] if o.get('kind')=='text')
    if p.get('locator') and norm(p['locator']) not in norm(text):
        yield '投影出处与页级记录不符。用 set_credit(页码, 短出处) 同步，或一并修改 citation、locator 和备注。'
    if p.get('locator') and norm(p['locator']) not in norm(p.get('notes','')):
        yield '备注中少了当前短出处。核对 locator 与 notes。'
    if p.get('speech') and not norm(p.get('notes','')).startswith(norm(p['speech'])):
        yield '当前备注与主讲文本不同。核对 speech 和 notes 的开头。'
    if any(norm(q) not in norm(p.get('notes','')) for q in p.get('qa') or []):
        yield '备答没有完整写入备注。核对问题与答案。'

def rehearsal(pages,brief):
    from attribution import checks
    rows=[];feedback=[];conflicts=[];checks_by_label={}
    start=0
    for i,p in enumerate(pages,1):
        e=entry(p)
        blocks=[v['text'] for v in p['items'] if v.get('kind')=='text' and v.get('name')!='citation']
        spoken=e['cue']
        for passage in e['evidence'].get('trial_sources',[]):
            feedback.append([i,f"复算分母 {passage['n']}，原文 p.{passage['page']} 来源 {passage['source']}。核对计数单位、实际尝试者、组别与例外。不能用平均、加权率或前一步分母。"])
        est=e['estimated_speech_s']
        def flag(s):feedback.append([i,s])
        from meaning import reminders
        notes=list(reminders(p,blocks))
        if notes:e['meaning_review']=notes
        for reminder in notes:flag(reminder['reason'])
        for effect in checks(p):checks_by_label.setdefault(effect,[]).append(i)
        combined=' '.join(blocks+[p['notes']])
        if re.search(r'(?i)请输入(?:标题|正文|您的)|单击此处添加|copy paste fonts|lorem ipsum|click to (?:add|edit)|your logo|待填写|TBD\b',combined):
            flag('可能残留模板示例文字，检查封面、页脚与实际导出页。')
        if re.search(r'\{\{(?:gap|counter|condition|when|values|[Rr]\d[^{}]*|[^{}]+\|[^{}]+)\}\}',combined):
            conflicts.append([i,'unfilled field'])
        scale=e['evidence'].get('projection')
        if scale and scale['illustrative_pt']<12 and e['role']!='cover':
            flag(f"按原图小字 8 pt 举例，投影约 {scale['illustrative_pt']} pt。检查真实图例。放大决定结论的分图，或在图旁补出读数、颜色和单位。")
        if e['evidence'].get('partial_row_review'):
            from subset import advice
            flag(advice(e['evidence']['partial_row_review']))
        if est>p['seconds']:flag(f'约需 {est} s，预算 {p["seconds"]} s。先删重复信息。')
        if p['seconds']>=30 and est<.40*p['seconds']:flag('讲稿短于预算。考虑把时间留给关键原图和讨论，无需填满。')
        tied=p.get('setup_note') or {}
        # Do not object to the one intentionally repeated condition in an otherwise different explanation.
        repeated=norm(tied.get('text','')) if tied.get('spoken') else ''
        if any(len(norm(t))>=18 and norm(t)!=repeated and norm(t) in norm(spoken) for t in blocks) or SequenceMatcher(None,norm(''.join(blocks)),norm(spoken),autojunk=False).ratio()>.73:
            flag('备注可能复读投影。选一项对照，解释为什么有这个差异，或这个结果能回答什么问题。')
        # A raw letter count treats two English sentences like a long Chinese paragraph.
        shown_s=seconds(' '.join(blocks[1:]))
        if shown_s>min(26,max(12,.80*p['seconds'])) and e['role']!='cover':
            flag(f'仅念投影正文约 {shown_s} 秒。检查是否还来得及读图和解释，把次要说明移到备注。')
        # A section name is valid, including on consecutive slides.
        # Review the section, body and evidence together in story.md.
        if e['evidence']['kind'] in ('table','chart','paper_figure','image') and e['role']!='cover':
            from meaning import evidence_in_talk
            if (not evidence_in_talk(p,spoken)
                    and not re.search(r'横轴|纵轴|曲线|分图|图例|散点|图中|上图|下图|左图|右图|照片|示意图|axis|legend|panel|figure|plot|photo|frame|\b(?:bar|row|table|curve|columns?)\b',spoken,re.I)):
                flag('讲稿与画面缺少可直接辨认的共同信息。核对组名、材料、工况或观测量，已说明白可保留。')
        if p.get('qa') and not re.search(r'[?？]',p['qa'][0]):flag('备答中应有具体追问。')
        for k,aliases in brief.get('terms',{}).items():
            if isinstance(aliases,str):aliases=[aliases]
            for alt in aliases:
                text=' '.join(blocks+[p['notes']]).replace(k,'')
                if alt and alt in text:flag(f'复核术语 {alt} / {k}')
        if tied or p.get('cell_fields') or e['evidence'].get('interval_plot') or any('display_row' in r for r in p['sources']):
            simulated=[dict(table=o['rows']) for o in p['items'] if o['kind']=='table']
            if tied:simulated.extend([o for o in p['items'] if o.get('name')=='Setup'])
            preview=dict(shapes=simulated)
            # A preview with notes must expose the same candidate text shapes as a reopened deck.
            if tied:
                preview['notes']=p['notes']
                simulated.extend(o for o in p['items'] if o.get('kind')=='text' and o.get('name')!='Setup')
            conflicts.extend([[i,z] for z in verify_lines(p,preview,preview_only=True)])
        rows.append(dict(slide=i,claim=p['claim']+('　'+p['topic'] if p.get('topic') and p.get('role')!='cover' and isinstance(p['topic'],str) and p['topic']!=p['claim'] else ''),start_s=start,seconds=p['seconds'],**e))
        start+=p['seconds']
    from meaning import continuity
    for m in continuity(pages)['review']:
        feedback.append([m['slide'],m['kind']+'  '+m['wording'][:100]+'  '+m['check']])
    for effect,ids in checks_by_label.items():
        feedback.append([','.join(map(str,ids)),effect])
    if len(rows)>2:
        if not any(r['qa'] for r in rows):feedback.append([0,'按场合准备最难的一问和证据，可用 qa=(问,答)。'])
        if len(rows)>=5 and not any(r['evidence']['kind']!='text' for r in rows):feedback.append([0,'全为文字，查找可用的原始证据。'])
    return dict(overview=dict(mode=brief['mode'],planned_s=start,estimated_speech_s=round(sum(r['estimated_speech_s'] for r in rows),1),
                             questions=sum(bool(r['qa']) for r in rows)),pages=rows,review=feedback,conflicts=conflicts,
                method='Planning heuristic at 230 CJK characters or 135 words per minute. No measured rehearsal. Excludes Q&A and locators.')

def handout(plan,folder):
    from meaning import write_continuity
    write_continuity(plan,folder)
    review=rehearsal(plan['pages'],plan['brief'])
    def clock(t):return f'{int(t)//60:02}:{int(t)%60:02}'
    en=plan['brief'].get('lang')=='en'
    text=['# Speaker notes' if en else '# 试讲与备答','',
          'Planned time, excluding Q&A. Rehearse with a timer.' if en else '以下为计划时间，备答不计入主讲。实际用时需试讲确认。','']
    for row in review['pages']:
        t=row['start_s']
        text+=[f"## {clock(t)}–{clock(t+row['seconds'])}　{row['slide']}. {row['claim']}",'',row['cue'],'']
        if row.get('qa'):text+=['**'+row['qa'][0]+'**','',row['qa'][1],'']
        if row.get('credit'):text+=[row['credit'],'']
    (folder/'rehearsal.md').write_text('\n'.join(text),encoding='utf-8')
    save(folder/'rehearsal.json',review)
