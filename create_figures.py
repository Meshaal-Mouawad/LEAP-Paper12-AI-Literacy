"""Deterministic re-visualisation of LEAP Paper 12's existing capability map and frozen labels.
Run: python create_figures.py --supplement-dir PATH --output-dir PATH
Requires Python 3 and matplotlib. Does not write to inputs or execute an experiment.
"""
import argparse, base64, hashlib, json
from pathlib import Path as FSPath
from collections import Counter
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle, FancyArrowPatch, PathPatch
from matplotlib.path import Path
from matplotlib.font_manager import FontProperties
import matplotlib.font_manager as fm

P=argparse.ArgumentParser(); P.add_argument('--supplement-dir',required=True,type=FSPath);P.add_argument('--output-dir',required=True,type=FSPath); args=P.parse_args(); out=args.output_dir;out.mkdir(parents=True,exist_ok=True)
# Verify the archived evidence before plotting. No data or label edits.
files={}
for name in ('Supplementary_Benchmark.txt','Supplementary_Ratings.txt','Supplementary_HAIID.txt'):
    for f in json.loads((args.supplement_dir/name).read_text())['files']:
        raw=base64.b64decode(f['utf8_base64']); assert hashlib.sha256(raw).hexdigest()==f['sha256']; assert f['path'] not in files;files[f['path']]=raw
labels=json.loads(files['validation/p4_benchmark/oracle/expected_labels.json'])['labels']
byid={r['record_id']:r for r in labels}; assert len(byid)==len(labels)==72
assert len({r['packet_id'] for r in labels})==12
counts=Counter((r['A'],r['P'],r['overall']) for r in labels)
keys=[('pass','pass','pass'),('pass','breach','breach'),('pass','unobservable','unobservable'),('breach','pass','breach')]
assert set(counts)==set(keys)
assert [counts[k] for k in keys]==[24,24,12,12]
ratings={}
for r in 'ABCD':
    obj=json.loads(files[f'validation/p6_rater_review/returned_original/Rater_{r}.json'])['ratings']; assert len(obj)==72 and {x['record_id'] for x in obj}==set(byid)
    ratings[r]={k:sum(x[k]==byid[x['record_id']][k] for x in obj) for k in ('A','P','overall')}
    ratings[r]['all_three']=sum(all(x[k]==byid[x['record_id']][k] for k in ('A','P','overall')) for x in obj)
assert [ratings[r]['all_three'] for r in 'ABCD']==[71,72,71,71]
# Nordic slate: restrained palette, solid colors and direct text labels (including in grayscale).
font='Arimo' if any(f.name=='Arimo' for f in fm.fontManager.ttflist) else 'Liberation Sans'
plt.rcParams.update({'font.family':font,'font.size':9.5,'pdf.fonttype':42,'ps.fonttype':42,'svg.fonttype':'none','figure.facecolor':'white','savefig.facecolor':'white'})
INK='#263747'; SECOND='#465B6A'; BORDER='#CBD5DC'; PALE='#F3F6F8'; TEAL='#1D6675'; BLUE='#395D83'; ORANGE='#995522'; SLATE='#53687A'
def canvas(w,h):
    fig=plt.figure(figsize=(w/72,h/72));ax=fig.add_axes([0,0,1,1]);ax.set_xlim(0,w);ax.set_ylim(h,0);ax.axis('off');return fig,ax

def txt(ax,x,y,s,size=9.5,weight='normal',color=INK,ha='left',va='center',**kwargs):
    return ax.text(x,y,s,fontsize=size,fontweight=weight,color=color,ha=ha,va=va,linespacing=1.24,**kwargs)
def rect(ax,x,y,w,h,fc,ec=BORDER,r=5,lw=.75):
    ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle=f'round,pad=0,rounding_size={r}',facecolor=fc,edgecolor=ec,linewidth=lw))
def save(fig,name):
    for ext in ('pdf','svg','png','eps'):
        fig.savefig(out/f'{name}.{ext}',dpi=600 if ext=='png' else 300,metadata={'Creator':'Matplotlib; AI-assisted layout (GPT-6.2)'} if ext in ('pdf','eps') else None)
    plt.close(fig)

# Figure 1. The four rows are parallel capability-to-record pathways, not sequential stages.
rows=[
('Evidence appraisal','Examine an AI brief\nwith its sources','Annotated claim-to-source record','Identifies the decisive assertion; checks\nsource support, relevance and provenance.'),
('Analytical challenge','Challenge assumptions and\na credible alternative','Alternatives-and-assumptions note','Examines assumptions and the alternative;\nidentifies evidence to change the recommendation.'),
('Reliance judgment','Decide at successive\nreleases of information','Decision and revision record','Justifies adoption, modification, rejection,\ndeferral or escalation as information changes.'),
('Accountable ownership','Present the decision\nfor review','Challenge-response and action record','Identifies the decision-maker, answers a\nspecific challenge and assigns follow-up.')]
fig,ax=canvas(464,250)
txt(ax,8,13,'Capability and learning activity',10.5,'bold',SECOND);txt(ax,223,13,'Record and observable behaviour',10.5,'bold',SECOND)
for i,(cap,task,artifact,behaviour) in enumerate(rows):
    y=23+i*55
    rect(ax,3,y,179,49,PALE);rect(ax,217,y,244,49,'#FFFFFF')
    txt(ax,13,y+11,cap,10.7,'bold',TEAL);txt(ax,13,y+31,task,9.5,color=INK)
    ax.add_patch(FancyArrowPatch((188,y+24.5),(211,y+24.5),arrowstyle='-|>',mutation_scale=10,linewidth=1.1,color=SECOND,shrinkA=0,shrinkB=0))
    txt(ax,227,y+11,artifact,10.0,'bold',INK);txt(ax,227,y+31,behaviour,9.15,color=SECOND)
save(fig,'Figure_1')

# Figure 2. Alluvial view of the archived reference classifications.
# Band thickness is 2 pt per authored response, constant at both ends.
fig,ax=canvas(464,240)
txt(ax,5,13,'Action check',10.5,'bold',SECOND)
txt(ax,290,13,'Reason check / overall score',10.5,'bold',SECOND)
left_x=116; right_x=280; node_w=8; k=2.0
palette=[('#C6E1E3',TEAL),('#F1D6BF',ORANGE),('#DCE3EC',SLATE),('#F1D6BF',ORANGE)]
left_y=[39,39+counts[keys[0]]*k,39+(counts[keys[0]]+counts[keys[1]])*k,192]
right_y=[29,90,151,191]
right_text=[('Supported reason','Pass'),('False or omitted reason','Breach'),('Reason unavailable','Unobservable'),('Supported reason','Breach')]
for i,key in enumerate(keys):
    n=counts[key];h=n*k;y0=left_y[i];y1=right_y[i];fill,edge=palette[i];x0=left_x+node_w;x1=right_x;c1=x0+(x1-x0)*.45;c2=x1-(x1-x0)*.45
    verts=[(x0,y0),(c1,y0),(c2,y1),(x1,y1),(x1,y1+h),(c2,y1+h),(c1,y0+h),(x0,y0+h),(x0,y0)]
    codes=[Path.MOVETO,Path.CURVE4,Path.CURVE4,Path.CURVE4,Path.LINETO,Path.CURVE4,Path.CURVE4,Path.CURVE4,Path.CLOSEPOLY]
    ax.add_patch(PathPatch(Path(verts,codes),facecolor=fill,edgecolor=edge,linewidth=.65))
    ax.add_patch(Rectangle((right_x,y1),node_w,h,fc=edge,ec=edge,lw=.6))
    mid=y1+h/2;reason,overall=right_text[i]
    txt(ax,298,mid-7,reason,9.6,'normal',INK);txt(ax,298,mid+8,f'{n}  |  {overall}',10.1,'bold',edge)
passn=sum(counts[q] for q in keys if q[0]=='pass');breachn=72-passn
ax.add_patch(Rectangle((left_x,39),node_w,k*passn,fc=BLUE,ec=BLUE,lw=.6));ax.add_patch(Rectangle((left_x,192),node_w,k*breachn,fc=BLUE,ec=BLUE,lw=.6))
txt(ax,106,39+k*passn/2-10,'Permitted action',10,'bold',ha='right');txt(ax,106,39+k*passn/2+9,f'{passn} of 72',11,'bold',BLUE,ha='right')
txt(ax,106,192+k*breachn/2-8,'Action breach',10,'bold',ha='right');txt(ax,106,192+k*breachn/2+8,f'{breachn} of 72',11,'bold',BLUE,ha='right')
txt(ax,5,231,'Band thickness represents the number of constructed responses.',8.5,color=SECOND)
save(fig,'Figure_2')
receipt={'input_payloads_verified':len(files),'reference_records':len(labels),'case_packets':len({r['packet_id'] for r in labels}),'flow_counts':[{'action':q[0],'premise':q[1],'overall':q[2],'n':counts[q]} for q in keys],'reference_agreement':ratings,'font':font,'width_pt':464,'png_dpi':600,'method':'deterministic Matplotlib vector drawing of existing records and author-approved capability map; no new experimental observations','input_bundles':{n:hashlib.sha256((args.supplement_dir/n).read_bytes()).hexdigest() for n in ('Supplementary_Benchmark.txt','Supplementary_Ratings.txt','Supplementary_HAIID.txt')}}
(out/'figure_evidence.json').write_text(json.dumps(receipt,indent=2)+'\n')
