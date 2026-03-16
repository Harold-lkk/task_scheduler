with open('/mnt/shared-storage-user/llmit/user/liukuikun/workspace/task_scheduler/vscode_extension/webview-ui/src/App.tsx', 'r') as f:
    content = f.read()

old_str = """{uniqueFiles.length > 0 && (
                        <div>
                            <strong style={{fontSize:'12px', display:'block', marginBottom:8}}>Click To Load Pipeline Configs:</strong>
                            <div style={{maxHeight:'200px', overflowY:'auto', background:'var(--vscode-editor-background)', border:'1px solid var(--vscode-panel-border)', borderRadius:'4px'}}>
                                {uniqueFiles.map((fp: any, i) => {
                                    const pName = fp.split('/projects/')[1]?.split('/')[0] || 'Unknown';
                                    const fileName = fp.split('/').pop();"""

# Oh, the last patch failed to apply because I replaced it in memory then wrote it back but skipped checking the match! Let's do it with a more targeted regex.

import re

def replace_lists(text):
    start_idx = text.find("{uniqueFiles.length > 0 && (")
    if start_idx == -1: return text
    
    end_idx = text.find(")}", start_idx) + 2
    if end_idx == 1: return text
    
    new_str = """{projectMeta.filter(m => m.name !== '.task_cache').length > 0 && (
                        <div>
                            <strong style={{fontSize:'12px', display:'block', marginBottom:8}}>Local Projects:</strong>
                            <div style={{maxHeight:'200px', overflowY:'auto', background:'var(--vscode-editor-background)', border:'1px solid var(--vscode-panel-border)', borderRadius:'4px'}}>
                                {projectMeta.filter(m => m.name !== '.task_cache').map((meta: any, i) => {
                                    const matchedConfig = configs.find(c => c.module.startsWith(meta.name + '.') || c.file_path?.includes('/' + meta.name + '/config.py'));
                                    const fp = matchedConfig ? matchedConfig.file_path : null;
                                    const pName = meta.name;
                                    return (
                                        <div key={i} style={{padding:'10px', borderBottom:'1px solid var(--vscode-panel-border)', display:'flex', justifyContent:'space-between', alignItems:'center'}}>
                                            <div>
                                                <strong style={{color:'var(--vscode-symbolIcon-classForeground)', fontSize:'13px'}}>{pName}</strong>
                                                <div style={{opacity:0.5, fontSize:'11px', marginTop:'4px'}}>{fp ? fp.split('/').pop() : 'No config.py found'}</div>
                                            </div>
                                            <div style={{display: 'flex', gap: '6px'}}>
                                                <button 
                                                    className="action-btn"
                                                    onClick={() => {
                                                        if (fp) {
                                                            vscode.postMessage({ command: 'loadProjectConfig', data: { projectPath: fp, projectName: pName } });
                                                        } else {
                                                            vscode.postMessage({ command: 'showError', data: 'Cannot find config.py for this project.' });
                                                        }
                                                    }}
                                                    style={{padding: '4px 10px', fontSize:'12px', opacity: fp ? 1 : 0.5}}
                                                    title={fp ? "Edit Canvas" : "No config.py found"}
                                                    disabled={!fp}
                                                >
                                                    ✏️ Edit
                                                </button>
                                                <button 
                                                    className="action-btn"
                                                    onClick={() => vscode.postMessage({ command: 'hubPush', data: { localName: pName } })}
                                                    style={{padding: '4px 10px', fontSize:'12px', background: 'transparent', color: 'var(--vscode-textLink-foreground)', border: '1px solid var(--vscode-textLink-foreground)'}}
                                                    title="Push to Hub Server"
                                                >
                                                    ☁️ Publish
                                                </button>
                                                <button 
                                                    className="action-btn"
                                                    onClick={() => vscode.postMessage({ command: 'hubPull', data: { localName: pName } })}
                                                    style={{padding: '4px 10px', fontSize:'12px', background: 'transparent', color: 'var(--vscode-errorForeground)', border: '1px solid var(--vscode-errorForeground)'}}
                                                    title="Pull Latest from Hub"
                                                >
                                                    ⬇️ Pull
                                                </button>
                                            </div>
                                        </div>
                                    )
                                })}
                            </div>
                        </div>
                    )}"""
    
    return text[:start_idx] + new_str + text[end_idx:]

with open('/mnt/shared-storage-user/llmit/user/liukuikun/workspace/task_scheduler/vscode_extension/webview-ui/src/App.tsx', 'w') as f:
    f.write(replace_lists(content))

