import React, { useState, useEffect } from 'react';
import './App.css';

// @ts-ignore
const vscode = acquireVsCodeApi();

let _idCounter = 0;
const getId = () => `node_` + (_idCounter++);

type TaskDef = {
  task_name: string;
  module: string;
  doc: string | null;
  config_schema: any;
  config_analysis: Record<string, any>;
};

const CUSTOM_TASK_DEF: TaskDef = {
    task_name: 'CUSTOM_PIPELINE',
    module: 'custom_logic',
    doc: 'A custom python logic block or inner wrapper',
    config_schema: {},
    config_analysis: {
        task_class_name: { type: 'string', title: 'Python Class Name', is_task_reference: false },
        work_dir: { type: 'string', title: 'Work Directory', is_task_reference: false },
        inner_task: { type: 'object', title: 'Child Logic Task', is_task_reference: true, target_task_type: 'Any' }
    }
};

export default function App() {
    const [view, setView] = useState('hub');
    const [hubTab, setHubTab] = useState('projects'); // 'projects' or 'runs'
    const [tasks, setTasks] = useState<TaskDef[]>([]);
    const [runHistory, setRunHistory] = useState<any[]>([]);
    const [projectMeta, setProjectMeta] = useState<any[]>([]);
    const [hubRepos, setHubRepos] = useState<string[]>([]);
    const [pipelineRoot, setPipelineRoot] = useState<any>(null);
    const [selectedId, setSelectedId] = useState<string | null>(null);
    const [projectName, setProjectName] = useState('');
    const [configs, setConfigs] = useState<any[]>([]);

    useEffect(() => {
        const handleMessage = (event: MessageEvent) => {
            const message = event.data;
            if (message.command === 'loadTasks') {
                const sorted = (message.data || []).sort((a: any, b: any) => a.task_name.localeCompare(b.task_name));
                setTasks(sorted);
            }
            if (message.command === 'loadConfigs') {
                setConfigs(message.data || []);
            }
            if (message.command === 'runsLoaded') {
                setRunHistory(message.data || []);
            }
            if (message.command === 'loadMeta') {
                setProjectMeta(message.data || []);
            }
            if (message.command === 'hubReposLoaded') {
                setHubRepos(message.data || []);
            }
            if (message.command === 'canvasLoaded') {
                setPipelineRoot(message.data.rootNode);
                setProjectName(message.data.projectName);
                setView('editor');
            }
            if (message.command === 'customTaskCreated') {
                const { nodeId, className } = message.data;
                setPipelineRoot((prev: any) => {
                    const mapRename = (node: any): any => {
                        if (!node) return node;
                        if (node.id === nodeId) return { ...node, task_type: className };
                        if (node.config) {
                            const newConfig: any = {};
                            let changed = false;
                            for (const k in node.config) {
                                const v = node.config[k];
                                if (v && v.id) {
                                    newConfig[k] = mapRename(v);
                                    if (newConfig[k] !== v) changed = true;
                                } else if (Array.isArray(v)) {
                                    newConfig[k] = v.map((item: any) => item && item.id ? mapRename(item) : item);
                                    if (newConfig[k] !== v) changed = true;
                                } else {
                                    newConfig[k] = v;
                                }
                            }
                            if (changed) return { ...node, config: newConfig };
                        }
                        return node;
                    };
                    return mapRename(prev);
                });
            }
            if (message.command === 'customTaskCanceled') {
                const { nodeId } = message.data;
                setPipelineRoot((prev: any) => {
                    if (prev?.id === nodeId) return null;
                    const mapRemove = (node: any): any => {
                        if (!node) return node;
                        if (node.config) {
                            const newConfig: any = {};
                            let changed = false;
                            for (const k in node.config) {
                                const v = node.config[k];
                                if (v && v.id) {
                                    if (v.id === nodeId) {
                                        newConfig[k] = null;
                                        changed = true;
                                    } else {
                                        newConfig[k] = mapRemove(v);
                                        if (newConfig[k] !== v) changed = true;
                                    }
                                } else if (Array.isArray(v)) {
                                    const filtered = v.filter((item: any) => item && item.id !== nodeId);
                                    newConfig[k] = filtered.map((item: any) => item && item.id ? mapRemove(item) : item);
                                    if (newConfig[k] !== v) changed = true;
                                } else {
                                    newConfig[k] = v;
                                }
                            }
                            if (changed) return { ...node, config: newConfig };
                        }
                        return node;
                    };
                    return mapRemove(prev);
                });
            }
        };
        window.addEventListener('message', handleMessage);
        
        // Notify VS Code that webview is ready
        vscode.postMessage({ command: 'ready' });
        vscode.postMessage({ command: 'refreshHubMarket' });
        
        return () => window.removeEventListener('message', handleMessage);
    }, []);

    useEffect(() => {
        if (view === 'hub' && hubTab === 'runs') {
            vscode.postMessage({ command: 'fetchRuns' });
        }
    }, [view, hubTab]);

    const getTaskDef = (name: string) => {
        if (name === 'CUSTOM_PIPELINE') return CUSTOM_TASK_DEF;
        const found = tasks.find(t => t.task_name === name);
        if (found) return found;

        // Draft Mock Definition
        return {
            task_name: name,
            module: 'virtual_draft',
            doc: 'Virtual Draft Component. Add tasks via drag/drop, then Generate.',
            config_schema: {},
            config_analysis: {
                _init_tasks: { type: 'array', title: 'Child Tasks (__init__ args)', is_task_reference: true, target_task_type: 'Any' },
                custom_config_param: { type: 'string', title: 'Sample Parameter', is_task_reference: false }
            }
        };
    };

    // Deep update node configs
    const updateNodeConfig = (tree: any, targetId: string, key: string, val: any): any => {
        if (!tree) return tree;
        if (tree.id === targetId) {
            return { ...tree, config: { ...(tree.config || {}), [key]: val } };
        }
        
        let newConfig = { ...(tree.config || {}) };
        let changed = false;
        Object.keys(newConfig).forEach(k => {
            if (newConfig[k] && newConfig[k].id) {
                const updatedChild = updateNodeConfig(newConfig[k], targetId, key, val);
                if (updatedChild !== newConfig[k]) {
                    newConfig[k] = updatedChild;
                    changed = true;
                }
            } else if (Array.isArray(newConfig[k])) {
                let anyChildChanged = false;
                const newArr = newConfig[k].map((child: any) => {
                    if (child && child.id) {
                        const updated = updateNodeConfig(child, targetId, key, val);
                        if (updated !== child) anyChildChanged = true;
                        return updated;
                    }
                    return child;
                });
                if(anyChildChanged) {
                    newConfig[k] = newArr;
                    changed = true;
                }
            }
        });
        if (changed) return { ...tree, config: newConfig };
        return tree;
    };

    const findNode = (tree: any, id: string | null): any => {
        if (!id || !tree) return null;
        if (tree.id === id) return tree;
        for (const k in (tree.config || {})) {
            const val = tree.config[k];
            if (val && val.id) {
                const f = findNode(val, id);
                if (f) return f;
            } else if (Array.isArray(val)) {
                for (const child of val) {
                    if (child && child.id) {
                        const f = findNode(child, id);
                        if(f) return f;
                    }
                }
            }
        }
        return null;
    };

    const selectedNode = findNode(pipelineRoot, selectedId);

    const handleDragStart = (e: React.DragEvent, taskName: string) => {
        e.dataTransfer.setData('taskType', taskName);
    };

    const handleDropInner = (e: React.DragEvent, parentId: string, fieldKey: string, isList: boolean = false) => {
        e.stopPropagation(); e.preventDefault();
        const taskName = e.dataTransfer.getData('taskType');
        if (!taskName) return;
        
        const newNode = { id: getId(), task_type: taskName, config: {} };
        const updatedRoot = updateNodeConfig(pipelineRoot, parentId, fieldKey, isList ? [...(findNode(pipelineRoot, parentId).config[fieldKey] || []), newNode] : newNode);
        setPipelineRoot(updatedRoot);
        setSelectedId(newNode.id);

        if (taskName === 'CUSTOM_PIPELINE') {
            vscode.postMessage({ command: 'promptCustomTask', data: { nodeId: newNode.id, projectName: projectName || 'default_project' } });
        }
    };

    const handleRootDrop = (e: React.DragEvent) => {
        e.preventDefault();
        if (pipelineRoot) return;
        const taskName = e.dataTransfer.getData('taskType');
        if (taskName) {
            const newNode = { id: getId(), task_type: taskName, config: {} };
            setPipelineRoot(newNode);
            setSelectedId(newNode.id);
            if (taskName === 'CUSTOM_PIPELINE') {
                vscode.postMessage({ command: 'promptCustomTask', data: { nodeId: newNode.id, projectName: projectName || 'default_project' } });
            }
        }
    };

    const renderTree = (node: any, fieldLabel?: string, parentId?: string, fieldExtKey?: string) => {
        if (!node) return null;
        const isSelected = selectedId === node.id;
        const def = getTaskDef(node.task_type);
        
        return (
            <div key={node.id} className="tree-node">
                {fieldLabel && <div className="tree-field-label">↳ {fieldLabel}</div>}
                <div 
                    className={`tree-item ${isSelected ? 'selected' : ''}`}
                    onClick={(e) => { e.stopPropagation(); setSelectedId(node.id); }}
                >
                    <div className="tree-item-title">
                        📦 {node.task_type === 'CUSTOM_PIPELINE' ? 'Custom Logic' : node.task_type}
                    </div>
                    {parentId && fieldExtKey && (
                        <button 
                            onClick={(e) => { e.stopPropagation(); setPipelineRoot(updateNodeConfig(pipelineRoot, parentId, fieldExtKey, null)); }}
                            style={{background:'transparent', border:'none', color:'var(--vscode-errorForeground)', cursor:'pointer', fontSize:'11px'}}
                        >✕</button>
                    )}
                </div>

                {def && def.config_analysis && (
                    <div className="tree-children">
                        {Object.entries(def.config_analysis).map(([key, field]: [string, any]) => {
                            if (!field.is_task_reference) return null;
                            const childVal = (node.config || {})[key];
                            
                            // Handling object / sub-task explicitly
                            return (
                                <div key={key} style={{marginBottom: 10}}>
                                    {childVal && childVal.id ? (
                                        renderTree(childVal, field.title || key, node.id, key)
                                    ) : (
                                        <div>
                                            <div className="tree-field-label">↳ {field.title || key} [Target: {field.target_task_type}]</div>
                                            <div 
                                                className="btn-add"
                                                onDragOver={e => e.preventDefault()}
                                                onDrop={e => handleDropInner(e, node.id, key)}
                                            >
                                                ↓ Drop {field.target_task_type || 'Task'} Here
                                            </div>
                                        </div>
                                    )}
                                </div>
                            );
                        })}
                    </div>
                )}
            </div>
        );
    };

    const renderProps = () => {
        if (!selectedNode) return <div style={{padding:20, color:'var(--vscode-descriptionForeground)'}}>Select a node to edit its configuration.</div>;
        const def = getTaskDef(selectedNode.task_type);
        if (!def) return <div style={{padding:20, color:'red'}}>Task Definition Not Found</div>;

        return (
            <div>
                <div className="panel-header" style={{borderBottom:'none'}}>
                    <span style={{fontSize:'14px', color:'var(--vscode-symbolIcon-classForeground)'}}>{def.task_name}</span>
                </div>
                <div style={{padding: '0 12px 12px 12px', fontSize: '11px', opacity: 0.7, borderBottom: '1px solid var(--vscode-panel-border)'}}>
                    {def.module}
                </div>

                {selectedNode.task_type === 'CUSTOM_PIPELINE' && (
                    <div style={{padding: '12px', borderBottom: '1px solid var(--vscode-panel-border)', backgroundColor: 'var(--vscode-editor-info-background)'}}>
                        <p style={{marginTop: 0, fontSize: '12px', color: 'var(--vscode-editorInfo-foreground)'}}>
                            Loading task definition or awaiting compilation...
                        </p>
                    </div>
                )}

                {def.module === 'virtual_draft' && (
                    <div style={{padding: '12px', borderBottom: '1px solid var(--vscode-panel-border)'}}>
                        <p style={{marginTop: 0, fontSize: '12px', opacity: 0.8}}>
                            This is a mock component in the designer. Drag inner tasks into its tree, then generate the python file.
                        </p>
                        <button className="action-btn" onClick={() => vscode.postMessage({ command: 'createCustomTaskFile', data: { projectName, node: selectedNode } })}>
                            ⚡ Generate Task Python File
                        </button>
                    </div>
                )}

                {def.config_analysis && Object.entries(def.config_analysis).map(([key, field]: [string, any]) => {
                    if (field.is_task_reference) return null; // rendered in tree

                    if (field.type === 'pydantic_model') {
                        const props = field.schema?.properties || {};
                        return (
                            <div key={key} style={{marginBottom: '12px', borderLeft: '2px solid var(--vscode-focusBorder)', paddingLeft: '10px', marginLeft: '2px'}}>
                                <div style={{fontSize: '12px', opacity: 0.8, marginBottom: '6px', fontWeight: 'bold'}}>{field.model_class} ({key})</div>
                                {Object.entries(props).map(([subK, subV]: [string, any]) => (
                                    <div className="form-group" key={subK}>
                                        <label>{subV.title || subK} <span style={{opacity:0.5, fontWeight:'normal'}}>({subV.type || 'any'})</span></label>
                                        {subV.type === 'boolean' ? (
                                            <input 
                                                type="checkbox" 
                                                style={{width: 'auto'}}
                                                checked={selectedNode.config?.[key]?.[subK] || false}
                                                onChange={e => {
                                                    const currentObj = selectedNode.config?.[key] || {};
                                                    setPipelineRoot(updateNodeConfig(pipelineRoot, selectedNode.id, key, { ...currentObj, [subK]: e.target.checked }));
                                                }}
                                            />
                                        ) : (
                                            <input 
                                                type={subV.type === 'integer' || subV.type === 'number' ? 'number' : 'text'}
                                                value={selectedNode.config?.[key]?.[subK] || ''}
                                                onChange={e => {
                                                    const currentObj = selectedNode.config?.[key] || {};
                                                    const val = (subV.type === 'integer' || subV.type === 'number') ? Number(e.target.value) : e.target.value;
                                                    setPipelineRoot(updateNodeConfig(pipelineRoot, selectedNode.id, key, { ...currentObj, [subK]: val }));
                                                }}
                                            />
                                        )}
                                    </div>
                                ))}
                            </div>
                        );
                    }

                    return (
                        <div className="form-group" key={key}>
                            <label>{field.title || key} <span style={{opacity:0.5, fontWeight:'normal'}}>({field.type})</span></label>
                            {field.type === 'boolean' ? (
                                <input 
                                    type="checkbox" 
                                    style={{width: 'auto'}}
                                    checked={selectedNode.config?.[key] || false}
                                    onChange={e => setPipelineRoot(updateNodeConfig(pipelineRoot, selectedNode.id, key, e.target.checked))}
                                />
                            ) : (
                                <input 
                                    type={field.type === 'integer' || field.type === 'number' ? 'number' : 'text'}
                                    value={selectedNode.config?.[key] || ''}
                                    onChange={e => setPipelineRoot(updateNodeConfig(pipelineRoot, selectedNode.id, key, field.type === 'number' ? Number(e.target.value) : e.target.value))}
                                />
                            )}
                        </div>
                    );
                })}
            </div>
        );
    };

    const handleCreateProject = () => {
        if (!projectName.trim()) return;
        vscode.postMessage({ command: 'createProject', data: { name: projectName } });
        setView('editor');
    };

    const handleSaveConfig = () => {
        // Build an annotated tree that includes module and config_schema info
        const buildAnnotatedTree = (node: any): any => {
            if (!node) return node;
            const def = getTaskDef(node.task_type);
            const models: any = {};
            if (def && def.config_analysis) {
                for (const k in def.config_analysis) {
                    if (def.config_analysis[k].type === 'pydantic_model') {
                        models[k] = def.config_analysis[k].model_class;
                    }
                }
            }
            const newNode = { ...node, __meta: { module: def?.module, task_name: def?.task_name, models } };
            if (newNode.config) {
                const newConfig: any = {};
                for (const [k, v] of Object.entries(newNode.config)) {
                    if (v && (v as any).id) {
                        newConfig[k] = buildAnnotatedTree(v);
                    } else if (Array.isArray(v)) {
                        newConfig[k] = v.map((item: any) => item && item.id ? buildAnnotatedTree(item) : item);
                    } else {
                        newConfig[k] = v;
                    }
                }
                newNode.config = newConfig;
            }
            return newNode;
        };

        const annotatedRoot = buildAnnotatedTree(pipelineRoot);
        vscode.postMessage({ command: 'saveConfig', data: { projectName, rootNode: annotatedRoot } });
    };

    if (view === 'editor') {
        return (
            <div className="app-container">
                {/* LEFT */}
                <div className="panel left-panel">
                    <div className="panel-header">
                        <button onClick={() => setView('hub')} style={{background:'none', border:'none', color:'inherit', cursor:'pointer', padding:0}}>← Hub</button>
                        <span>Components</span>
                    </div>
                    <div style={{flex: 1, overflowY: 'auto', padding: '10px 0'}}>
                        <div style={{marginBottom: 15}}>
                            <div style={{padding: '0 10px', fontSize: '11px', fontWeight: 'bold', opacity: 0.6, marginBottom: 5}}>STRUCTURAL</div>
                            <div className="task-item" draggable onDragStart={(e) => handleDragStart(e, 'CUSTOM_PIPELINE')} style={{borderLeft: '4px solid var(--vscode-charts-purple)'}}>
                                <strong>✨ Custom Pipeline Task</strong>
                            </div>
                        </div>

                        <div style={{marginBottom: 15}}>
                            <div style={{padding: '0 10px', fontSize: '11px', fontWeight: 'bold', opacity: 0.6, marginBottom: 5}}>SYSTEM TASKS</div>
                            {tasks.filter(t => t.module.startsWith('task_scheduler')).map(t => (
                                <div key={t.task_name} className="task-item" draggable onDragStart={(e) => handleDragStart(e, t.task_name)} style={{borderLeft: '4px solid var(--vscode-charts-blue)'}}>
                                    <strong>{t.task_name}</strong>
                                    <span style={{fontSize:'10px', opacity: 0.6}}>{t.module.split('.').pop()}</span>
                                </div>
                            ))}
                        </div>

                        {projectMeta.map(meta => {
                            const pTasks = tasks.filter(t => t.module.startsWith(`${meta.name}.tasks.`));
                            if (pTasks.length === 0) return null;
                            const isHub = meta.type !== 'Local';
                            return (
                                <div key={meta.name} style={{marginBottom: 15}}>
                                    <div style={{padding: '0 10px', fontSize: '11px', fontWeight: 'bold', opacity: 0.6, marginBottom: 5, display: 'flex', justifyContent: 'space-between'}} title={meta.readme}>
                                        <span style={{textTransform: 'uppercase'}}>{isHub ? '🌐 HUB: ' : '📁 PROJECT: '}{meta.name}</span>
                                    </div>
                                    {pTasks.map(t => (
                                        <div key={t.task_name} className="task-item" draggable onDragStart={(e) => handleDragStart(e, t.task_name)} style={{borderLeft: `4px solid ${isHub ? 'var(--vscode-charts-yellow)' : 'var(--vscode-charts-green)'}`, display: 'flex', justifyContent: 'space-between', alignItems: 'center'}}>
                                            <div>
                                                <strong style={{display: 'block'}}>{t.task_name}</strong>
                                                <span style={{fontSize:'10px', opacity: 0.6}}>{t.module.split('.').pop()}</span>
                                            </div>
                                            {t.file_path && (
                                                <button title="Open Source File" onClick={(e) => { e.stopPropagation(); vscode.postMessage({ command: 'openFile', data: t.file_path })}} style={{background: 'none', border:'none', color:'var(--vscode-textLink-foreground)', cursor:'pointer', padding: '2px'}}>↗</button>
                                            )}
                                        </div>
                                    ))}
                                </div>
                            );
                        })}
                    </div>
                </div>

                {/* MIDDLE */}
                <div className="panel middle-panel">
                    <div className="panel-header">Pipeline Assembly ({projectName || 'Scratchpad'})</div>
                    <div className="tree-container" onDragOver={e => e.preventDefault()} onDrop={handleRootDrop}>
                        {!pipelineRoot ? (
                            <div style={{height: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center', opacity: 0.5}}>
                                <div style={{textAlign: 'center', padding: '40px', border: '2px dashed var(--vscode-panel-border)', borderRadius: '12px'}}>
                                    <h3 style={{marginTop: 0}}>Drop Root Task Here</h3>
                                </div>
                            </div>
                        ) : renderTree(pipelineRoot)}
                    </div>
                    <div style={{position:'absolute', bottom:0, left:0, right:0, padding: 10, background: 'var(--vscode-editor-background)', borderTop: '1px solid var(--vscode-panel-border)', display: 'flex', justifyContent: 'space-between', zIndex: 10}}>
                        <button className="action-btn secondary" onClick={() => setPipelineRoot(null)}>Clear Canvas</button>
                        <div style={{display: 'flex', gap: '8px'}}>
                            <button className="action-btn secondary" onClick={() => vscode.postMessage({ command: 'rescan' })}>🔄 Refresh Env</button>
                            <button className="action-btn" onClick={handleSaveConfig}>💾 Save Config</button>
                            <button className="action-btn" style={{backgroundColor: 'var(--vscode-testing-iconPassed)'}} onClick={() => {
                                handleSaveConfig();
                                setTimeout(() => vscode.postMessage({ command: 'runPipeline', data: { projectName } }), 500);
                            }}>▶ Run</button>
                        </div>
                    </div>
                </div>

                {/* RIGHT */}
                <div className="panel right-panel">
                    <div className="panel-header">Properties</div>
                    <div style={{flex: 1, overflowY: 'auto'}}>
                        {renderProps()}
                    </div>
                </div>
            </div>
        );
    }

    const uniqueFiles = Array.from(new Set(configs.map(c => c.file_path)));

    return (
        <div style={{ padding: '40px', maxWidth: '1000px', margin: '0 auto', display: 'flex', flexDirection: 'column', alignItems: 'center' }}>
            <div style={{display: 'flex', gap: '20px', marginBottom: '20px', alignItems: 'baseline'}}>
                <h1 style={{ fontSize: '28px', margin: 0, color: 'var(--vscode-foreground)' }}>Task Scheduler Builder</h1>
                <div style={{display: 'flex', background: 'var(--vscode-editorWidget-background)', border: '1px solid var(--vscode-panel-border)', borderRadius: '4px', overflow: 'hidden'}}>
                    <button style={{padding: '6px 12px', cursor: 'pointer', background: hubTab === 'projects' ? 'var(--vscode-button-background)' : 'transparent', color: hubTab === 'projects' ? 'var(--vscode-button-foreground)' : 'inherit', border: 'none'}} onClick={() => setHubTab('projects')}>Projects & Hub</button>
                    <button style={{padding: '6px 12px', cursor: 'pointer', background: hubTab === 'runs' ? 'var(--vscode-button-background)' : 'transparent', color: hubTab === 'runs' ? 'var(--vscode-button-foreground)' : 'inherit', border: 'none'}} onClick={() => setHubTab('runs')}>Pipeline Runs</button>
                </div>
            </div>
            
            {hubTab === 'projects' ? (
                <>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '30px', width: '100%' }}>
                    {/* Panel 1: Create Project */}
                <div style={{ padding: '24px', background: 'var(--vscode-sideBar-background)', border: '1px solid var(--vscode-panel-border)', borderRadius: '8px', display: 'flex', flexDirection: 'column', gap: '16px' }}>
                    <h2 style={{margin:0, fontSize:'16px'}}>Create New Pipeline Project</h2>
                    <input 
                        type="text" 
                        placeholder="Project Name (e.g. my_evaluation_flow)" 
                        value={projectName}
                        onChange={(e) => setProjectName(e.target.value)}
                        style={{ padding: '10px', background: 'var(--vscode-input-background)', color: 'var(--vscode-input-foreground)', border: '1px solid var(--vscode-input-border)', borderRadius: '4px' }}
                    />
                    <button 
                        className="action-btn" 
                        disabled={!projectName.trim()}
                        onClick={handleCreateProject}
                        style={{ padding: '10px', fontSize: '14px', opacity: projectName.trim() ? 1 : 0.5 }}
                    >
                        + Create Project
                    </button>
                    
                    <div style={{marginTop:'auto', paddingTop: '20px', borderTop: '1px dashed var(--vscode-panel-border)'}}>
                        <button 
                            className="action-btn" 
                            style={{ background: 'transparent', color: 'var(--vscode-descriptionForeground)', border: '1px dashed var(--vscode-panel-border)', width: '100%' }}
                            onClick={() => {
                                if(!projectName) setProjectName('default_project');
                                setPipelineRoot(null);
                                setView('editor');
                            }}
                        >
                            Open Empty Scratchpad Canvas
                        </button>
                    </div>
                </div>

                {/* Panel 2: Stats & Existing Configs */}
                <div style={{ padding: '24px', background: 'var(--vscode-sideBar-background)', border: '1px solid var(--vscode-panel-border)', borderRadius: '8px', display: 'flex', flexDirection: 'column', gap: '16px' }}>
                    <h2 style={{margin:0, fontSize:'16px'}}>Existing Environment</h2>
                    <div style={{fontSize:'13px', opacity: 0.8}}>Loaded {tasks.length} python Tasks across the workspace.</div>
                    
                    {projectMeta.filter((m: any) => m.name !== '.task_cache').length > 0 && (
                        <div>
                            <strong style={{fontSize:'12px', display:'block', marginBottom:8}}>Local Projects:</strong>
                            <div style={{maxHeight:'200px', overflowY:'auto', background:'var(--vscode-editor-background)', border:'1px solid var(--vscode-panel-border)', borderRadius:'4px'}}>
                                {projectMeta.filter((m: any) => m.name !== '.task_cache').map((meta: any, i: number) => {
                                    const fp = meta.config_file || null;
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
                    )}
                </div>
            </div>

            {/* Panel 3: Git Hub Market Grid */}
            <div style={{ width: '100%', padding: '24px', background: 'var(--vscode-sideBar-background)', border: '1px solid var(--vscode-panel-border)', borderRadius: '8px', marginTop: '30px' }}>
                <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px'}}>
                    <h2 style={{margin:0, fontSize:'16px'}}>☁️ Hub Market (Git Center)</h2>
                    <button className="action-btn" onClick={() => vscode.postMessage({ command: 'refreshHubMarket' })} style={{padding: '5px 15px', background: 'transparent', border: '1px solid var(--vscode-panel-border)'}}>🔄 Refresh Hub</button>
                </div>
                {hubRepos.length === 0 ? (
                    <div style={{fontSize: '13px', opacity: 0.6, padding: '20px', textAlign: 'center'}}>No template repositories found in Hub. Publish a local project to create one.</div>
                ) : (
                    <div style={{display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(250px, 1fr))', gap: '15px'}}>
                        {hubRepos.map((repo, i) => (
                            <div key={i} style={{padding: '16px', border: '1px solid var(--vscode-panel-border)', borderRadius: '6px', background: 'var(--vscode-editor-background)'}}>
                                <strong style={{fontSize: '14px', color: 'var(--vscode-charts-yellow)', display: 'block', marginBottom: '8px'}}>{repo}</strong>
                                <div style={{fontSize: '12px', opacity: 0.7, marginBottom: '16px'}}>Git Bare Repository</div>
                                <button 
                                    className="action-btn"
                                    style={{width: '100%', display: 'flex', justifyContent: 'center', gap: '5px'}}
                                    onClick={() => {
                                        const localName = window.prompt(`Clone '${repo}' to local project name:`, repo);
                                        if (localName) {
                                            vscode.postMessage({ command: 'hubClone', data: { repoName: repo, localName } });
                                        }
                                    }}
                                >
                                    <span>📦 Clone to Local</span>
                                </button>
                            </div>
                        ))}
                    </div>
                )}
            </div>
            </>
            ) : (
                <div style={{ width: '100%', padding: '24px', background: 'var(--vscode-sideBar-background)', border: '1px solid var(--vscode-panel-border)', borderRadius: '8px' }}>
                    <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px'}}>
                        <h2 style={{margin:0, fontSize:'16px'}}>📊 Pipeline Run History</h2>
                        <button className="action-btn" onClick={() => vscode.postMessage({ command: 'fetchRuns' })} style={{padding: '5px 15px', background: 'transparent', border: '1px solid var(--vscode-panel-border)'}}>🔄 Refresh</button>
                    </div>
                    {runHistory.length === 0 ? (
                        <div style={{fontSize: '13px', opacity: 0.6, padding: '20px', textAlign: 'center'}}>No run history found.</div>
                    ) : (
                        <table style={{width: '100%', textAlign: 'left', borderCollapse: 'collapse', fontSize: '13px'}}>
                            <thead>
                                <tr style={{borderBottom: '1px solid var(--vscode-panel-border)', opacity: 0.8}}>
                                    <th style={{padding: '10px 5px'}}>ID</th>
                                    <th style={{padding: '10px 5px'}}>Pipeline</th>
                                    <th style={{padding: '10px 5px'}}>Status</th>
                                    <th style={{padding: '10px 5px'}}>Start Time</th>
                                    <th style={{padding: '10px 5px'}}>End Time</th>
                                    <th style={{padding: '10px 5px'}}>Action</th>
                                </tr>
                            </thead>
                            <tbody>
                                {runHistory.map(run => (
                                    <tr key={run.id} style={{borderBottom: '1px solid var(--vscode-panel-border)', opacity: run.status.includes('⏳') ? 1 : 0.8}}>
                                        <td style={{padding: '10px 5px'}}>#{run.id}</td>
                                        <td style={{padding: '10px 5px', fontWeight: 'bold'}}>{run.pipeline_name}</td>
                                        <td style={{padding: '10px 5px'}}>{run.status}</td>
                                        <td style={{padding: '10px 5px'}}>{run.start_time}</td>
                                        <td style={{padding: '10px 5px'}}>{run.end_time || '-'}</td>
                                        <td style={{padding: '10px 5px'}}>
                                            <button 
                                                className="action-btn" 
                                                style={{padding: '3px 8px'}}
                                                onClick={() => {
                                                    const pName = run.config_path.split('/projects/')[1]?.split('/')[0] || run.pipeline_name;
                                                    vscode.postMessage({ command: 'loadProjectConfig', data: { projectPath: run.config_path, projectName: pName } });
                                                }}
                                            >🕵️ Inspect</button>
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    )}
                </div>
            )}
        </div>
    );
}
