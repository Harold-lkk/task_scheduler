import * as vscode from 'vscode';
import * as cp from 'child_process';
import * as path from 'path';
import * as fs from 'fs';

export function activate(context: vscode.ExtensionContext) {
    console.log('Task Scheduler UI extension is now active!');

    let disposable = vscode.commands.registerCommand('task-scheduler.openCanvas', () => {
        const panel = vscode.window.createWebviewPanel(
            'taskSchedulerCanvas',
            'Task Scheduler: Hub & Canvas',
            vscode.ViewColumn.One,
            {
                enableScripts: true,
                retainContextWhenHidden: true,
                localResourceRoots: [
                    vscode.Uri.file(path.join(context.extensionPath, 'webview-ui', 'public'))
                ]
            }
        );

        // Webview HTML
        const scriptUri = panel.webview.asWebviewUri(vscode.Uri.file(
            path.join(context.extensionPath, 'webview-ui', 'public', 'build', 'bundle.js')
        ));
        const styleUri = panel.webview.asWebviewUri(vscode.Uri.file(
            path.join(context.extensionPath, 'webview-ui', 'public', 'build', 'bundle.css')
        ));
        
        panel.webview.html = `
            <!DOCTYPE html>
            <html lang="en">
            <head>
                <meta charset="UTF-8">
                <meta name="viewport" content="width=device-width, initial-scale=1.0">
                <title>Task Scheduler</title>
                <link rel="stylesheet" href="${styleUri}">
                <style>
                    body { margin: 0; padding: 0; height: 100vh; background: var(--vscode-editor-background); color: var(--vscode-editor-foreground); font-family: var(--vscode-font-family); }
                </style>
            </head>
            <body>
                <div id="root"></div>
                <script src="${scriptUri}"></script>
            </body>
            </html>
        `;

        // 读取全局配置路径
        const config = vscode.workspace.getConfiguration('taskScheduler');
        const globalHub = config.get<string>('globalHubPath', '');
        const localHub = config.get<string>('localHubPath', '');

        // 依然保留当前工作路径的读取作为 fallback 和项目特有路径
        const workspaceFolders = vscode.workspace.workspaceFolders;
        let workspaceRoot = workspaceFolders ? workspaceFolders[0].uri.fsPath : '/mnt/shared-storage-user/llmit/user/liukuikun/workspace/task_scheduler';

        const effectiveLocalHub = localHub || path.join(workspaceRoot, 'projects');
        const effectiveGlobalHub = globalHub || path.join(workspaceRoot, 'hub');

        let cachedTasks: any = null;
        let cachedConfigs: any = null;

        const pythonScript = path.join(context.extensionPath, 'python', 'scanner.py');
        

        const runScanner = () => {
            cp.exec(`/mnt/shared-storage-user/liukuikun/miniconda3/envs/xtuner_dev/bin/python "${pythonScript}" "${workspaceRoot}" "${effectiveLocalHub}" "${effectiveGlobalHub}"`, { maxBuffer: 1024 * 1024 * 10 }, (error, stdout, stderr) => {
                if (stdout) {
                    try {
                        const jsonStart = stdout.indexOf('{');
                        if(jsonStart !== -1) {
                            const jsonStr = stdout.substring(jsonStart);
                            const scanResult = JSON.parse(jsonStr);
                            cachedTasks = scanResult.tasks;
                            cachedConfigs = scanResult.project_configs;
                            
                            panel.webview.postMessage({ command: 'loadTasks', data: cachedTasks });
                            panel.webview.postMessage({ command: 'loadConfigs', data: cachedConfigs });
                            panel.webview.postMessage({ command: 'loadMeta', data: scanResult.project_meta || [] });
                        }
                    } catch(e) {
                        console.error('JSON Error', e);
                    }
                } else {
                    console.error(stderr);
                }
            });
        };

        // Initial scan
        runScanner();
        
        panel.webview.onDidReceiveMessage(async message => {
            if (message.command === 'ready') {
                if (cachedTasks) {
                    panel.webview.postMessage({ command: 'loadTasks', data: cachedTasks });
                    panel.webview.postMessage({ command: 'loadConfigs', data: cachedConfigs });
                }
            } else if (message.command === 'rescan') {
                runScanner();
            } else if (message.command === 'createProject') {
                const projName = message.data.name;
                const projRoot = path.join(effectiveLocalHub, projName);
                const tasksDir = path.join(projRoot, 'tasks');
                
                try {
                    if (!fs.existsSync(projRoot)) fs.mkdirSync(projRoot, { recursive: true });
                    if (!fs.existsSync(tasksDir)) fs.mkdirSync(tasksDir, { recursive: true });
                    // Provide empty init to make it a python module
                    if (!fs.existsSync(path.join(tasksDir, '__init__.py'))) fs.writeFileSync(path.join(tasksDir, '__init__.py'), '');
                    
                    const configPath = path.join(projRoot, 'config.py');
                    if (!fs.existsSync(configPath)) {
                        fs.writeFileSync(configPath, `from pydantic import BaseModel\n\nclass ${projName.charAt(0).toUpperCase() + projName.slice(1)}PipelineConfig(BaseModel):\n    pass\n`);
                    }
                    vscode.window.showInformationMessage(`Project '${projName}' initialized successfully!`);
                } catch(e) {
                    vscode.window.showErrorMessage(`Failed to create project: ${e}`);
                }

            } else if (message.command === 'saveConfig') {
                const { projectName, rootNode } = message.data;
                const projRoot = path.join(effectiveLocalHub, projectName);
                if (!fs.existsSync(projRoot)) fs.mkdirSync(projRoot, { recursive: true });

                const tmpJsonPath = path.join(projRoot, '.temp_ast.json');
                fs.writeFileSync(tmpJsonPath, JSON.stringify(rootNode, null, 4));

                // If user selected generic name, default it to simple config.py else try to find existing _config.py
                const configPath = path.join(projRoot, 'config.py');
                const generatorScript = path.join(context.extensionPath, 'python', 'generator.py');
                
                cp.exec(`python3 "${generatorScript}" "${tmpJsonPath}" "${projectName}"`, (err, stdout, stderr) => {
                    try { fs.unlinkSync(tmpJsonPath); } catch(e){} // 隐藏无用的中间 JSON

                    if (!err && stdout) {
                        fs.writeFileSync(configPath, stdout);
                        vscode.window.showInformationMessage(`Successfully generated runnable ${projectName}/config.py!`);
                        vscode.workspace.openTextDocument(configPath).then(doc => {
                            vscode.window.showTextDocument(doc);
                        });
                    } else {
                        vscode.window.showErrorMessage(`Failed to generate config.py: ${stderr || err}`);
                    }
                });
            } else if (message.command === 'loadProjectConfig') {
                const { projectPath, projectName } = message.data;
                const loaderScript = path.join(context.extensionPath, 'python', 'loader.py');
                
                cp.exec(`python3 "${loaderScript}" "${projectPath}" "${effectiveLocalHub}"`, { maxBuffer: 1024 * 1024 * 10 }, (err, stdout, stderr) => {
                    if (stdout) {
                        try {
                            const jsonStart = stdout.indexOf('{');
                            if(jsonStart !== -1) {
                                const result = JSON.parse(stdout.substring(jsonStart));
                                if (result.error) {
                                    vscode.window.showErrorMessage('Parse Error: ' + result.error);
                                } else if (result.rootNode) {
                                    panel.webview.postMessage({ command: 'canvasLoaded', data: { rootNode: result.rootNode, projectName } });
                                }
                            }
                        } catch(e) {
                             vscode.window.showErrorMessage(`Failed to parse script output: ${e}. Output was: ${stdout.substring(0, 100)}`);
                        }
                    } else {
                         vscode.window.showErrorMessage(`Loader Failed: ${stderr || err}`);
                    }
                });
            } else if (message.command === 'showError') {
                vscode.window.showErrorMessage(message.data);
            } else if (message.command === 'openFile') {
                vscode.workspace.openTextDocument(message.data).then(doc => {
                    vscode.window.showTextDocument(doc);
                }, err => {
                    vscode.window.showErrorMessage(`Failed to open file: ${err}`);
                });
            } else if (message.command === 'openFile') {
                vscode.workspace.openTextDocument(message.data).then(doc => {
                    vscode.window.showTextDocument(doc);
                }, err => {
                    vscode.window.showErrorMessage(`Failed to open file: ${err}`);
                });
            } else if (message.command === 'runPipeline') {
                const projName = message.data.projectName;
                if (!projName) {
                    vscode.window.showErrorMessage('No project name to run.');
                    return;
                }
                const config = vscode.workspace.getConfiguration('taskScheduler');
                const localHub = config.get<string>('localHubPath', '');
                const targetDir = effectiveLocalHub;
                const term = vscode.window.createTerminal(`Run Pipeline: ${projName}`);
                term.show();
                term.sendText(`export PYTHONPATH="${targetDir}:$PYTHONPATH" && cd "${targetDir}" && task_scheduler "${projName}/config.py" "${projName}" --db_path="${path.join(effectiveLocalHub, '.task_cache', 'pipeline_runs.db')}"`);
            } else if (message.command === 'refreshHubMarket') {
                const hubDir = effectiveGlobalHub;
                if (!fs.existsSync(hubDir)) fs.mkdirSync(hubDir, { recursive: true });
                fs.readdir(hubDir, (err, files) => {
                    if (!err) {
                        const repos = files.filter(f => f.endsWith('.git')).map(f => f.replace('.git', ''));
                        panel.webview.postMessage({ command: 'hubReposLoaded', data: repos });
                    }
                });
            } else if (message.command === 'fetchRuns') {
                const fetchScript = path.join(context.extensionPath, 'python', 'get_runs.py');
                cp.exec(`python3 "${fetchScript}" "${effectiveLocalHub}"`, (err, stdout, stderr) => {
                    if (stdout) {
                        try {
                            const data = JSON.parse(stdout);
                            panel.webview.postMessage({ command: 'runsLoaded', data });
                        } catch(e) {
                            console.error('Runs JSON err:', e);
                        }
                    }
                });
            } else if (message.command === 'hubClone') {
                const hubDir = effectiveGlobalHub;
                const { repoName, localName } = message.data;
                const repoPath = path.join(hubDir, `${repoName}.git`);
                const localPath = path.join(effectiveLocalHub, localName);
                
                if (fs.existsSync(localPath)) {
                    vscode.window.showErrorMessage(`Local project '${localName}' already exists.`);
                    return;
                }
                cp.exec(`git clone "${repoPath}" "${localPath}"`, (err, stdout, stderr) => {
                    if (err) vscode.window.showErrorMessage(`Clone failed: ${stderr || err}`);
                    else {
                        vscode.window.showInformationMessage(`Successfully cloned ${repoName} to projects/${localName}! Please restart extension to scan new tasks.`);
                        // Optional: you can call trigger-re-scan python right here
                    }
                });
            } else if (message.command === 'hubPull') {
                const hubDir = effectiveGlobalHub;
                const localName = message.data.localName;
                const localPath = path.join(effectiveLocalHub, localName);
                
                const repoPath = path.join(hubDir, `${localName}.git`);

                if (!fs.existsSync(repoPath)) {
                    vscode.window.showErrorMessage(`[Pull Failed] Global hub repository does not exist: ${repoPath}`);
                    return;
                }

                // If local directory doesn't exist at all, we can fallback to clone
                if (!fs.existsSync(localPath)) {
                    cp.exec(`git clone "${repoPath}" "${localPath}"`, (err, stdout, stderr) => {
                        if (err) vscode.window.showErrorMessage(`Auto-clone failed: ${stderr || err}`);
                        else vscode.window.showInformationMessage(`Folder didn't exist, successfully cloned ${localName}!`);
                    });
                    return;
                }

                const pullScript = `
                    cd "${localPath}" || exit 1
                    git remote remove hub 2>/dev/null || true
                    git remote add hub "${repoPath}"
                    BRANCH=$(git rev-parse --abbrev-ref HEAD || echo master)
                    git pull origin $BRANCH || git pull hub $BRANCH
                `;
                cp.exec(pullScript, (err, stdout, stderr) => {
                    if (err) vscode.window.showErrorMessage(`Pull failed: ${stderr}`);
                    else vscode.window.showInformationMessage(`Pulled latest for ${localName}!`);
                });
            } else if (message.command === 'hubPush') {
                const hubDir = effectiveGlobalHub;
                if (!fs.existsSync(hubDir)) fs.mkdirSync(hubDir, { recursive: true });
                
                const localName = message.data.localName;
                const localPath = path.join(effectiveLocalHub, localName);
                const repoPath = path.join(hubDir, `${localName}.git`);

                if (!fs.existsSync(localPath)) {
                    vscode.window.showErrorMessage(`[Push Failed] Local folder does not exist: ${localPath}`);
                    return;
                }
                
                const pushScript = `
                    cd "${localPath}" || exit 1
                    if [ ! -d ".git" ]; then
                        git init
                        git add .
                        git commit -m "Initial commit from UI"
                    else
                        git add .
                        git commit -m "Update from UI" || true
                    fi
                    if [ ! -d "${repoPath}" ]; then
                        mkdir -p "${repoPath}"
                        git init --bare "${repoPath}"
                    fi
                    git remote remove hub 2>/dev/null || true
                    git remote add hub "${repoPath}"
                    BRANCH=$(git rev-parse --abbrev-ref HEAD || echo master)
                    git push hub $BRANCH
                `;
                cp.exec(pushScript, (err, stdout, stderr) => {
                    if (err) vscode.window.showErrorMessage(`Publish to Hub failed: ${stderr}`);
                    else {
                        vscode.window.showInformationMessage(`Successfully published '${localName}' to Hub Market!`);
                        panel.webview.postMessage({ command: 'refreshHubMarket' });
                    }
                });
            } else if (message.command === 'promptCustomTask') {
                const { nodeId, projectName } = message.data;
                const className = await vscode.window.showInputBox({
                    prompt: 'Enter new Custom Task Class Name (e.g. DataFilterTask)',
                    placeHolder: 'MyCustomTask'
                });
                
                if (className) {
                    panel.webview.postMessage({ command: 'customTaskCreated', data: { nodeId, className } });
                } else {
                    panel.webview.postMessage({ command: 'customTaskCanceled', data: { nodeId } });
                }
            } else if (message.command === 'createCustomTaskFile') {
                const projName = message.data.projectName || 'default_project';
                const node = message.data.node;
                if (!node || !node.task_type) return;

                const className = node.task_type;
                const targetDir = path.join(effectiveLocalHub, projName, 'tasks');
                fs.mkdirSync(targetDir, { recursive: true });
                
                const snakeCaseName = className.replace(/([A-Z])/g, "_$1").toLowerCase().replace(/^_/, '');
                const targetPath = path.join(targetDir, `${snakeCaseName}.py`);
                
                if (!fs.existsSync(targetPath)) {
                    // Inspect init_tasks logic to write correct constructor
                    let initArgs = '';
                    let innerAssigns = '';
                    let imports = '';
                    
                    if (node.config && node.config._init_tasks && Array.isArray(node.config._init_tasks)) {
                        node.config._init_tasks.forEach((t: any, idx: number) => {
                            if (!t) return;
                            const tName = t.task_type;
                            initArgs += `, task_${idx}: Task`;
                            innerAssigns += `        self.task_${idx} = task_${idx}\n`;
                            // Minimal import stub (in reality the scanner will handle cross imports when generator creates config.py) 
                        });
                    }

                    const code = `from task_scheduler.task import Task
from pydantic import BaseModel, ConfigDict

class ${className}Config(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)
    pass

class ${className}(Task):
    def __init__(self, config: ${className}Config${initArgs}, **kwargs):
        super().__init__(**kwargs)
        self.config = config
${innerAssigns}

    def execute(self, *args, session_id: str | int = 0,  **kwargs):
        print(f"Executing custom task with config {self.config}")
        return "Success"
`;
                    fs.writeFileSync(targetPath, code);
                }
                
                const doc = await vscode.workspace.openTextDocument(targetPath);
                await vscode.window.showTextDocument(doc);
                // trigger rescan so the new task appears and the virtual draft resolves
                setTimeout(() => runScanner(), 1000);
            } else if (message.command === 'createCustomTask') {
                const projName = message.data.projectName || 'default_project';
                const requestedClassName = message.data.className;  // Handled specifically for the "CUSTOM_PIPELINE" new behavior
                
                const targetDir = path.join(effectiveLocalHub, projName, 'tasks');
                fs.mkdirSync(targetDir, { recursive: true });
                
                if (requestedClassName) {
                    // Try to generate directly derived from the requested ClassName (snake_case conversion for filename)
                    const snakeCaseName = requestedClassName.replace(/([A-Z])/g, "_$1").toLowerCase().replace(/^_/, '');
                    const targetPath = path.join(targetDir, `${snakeCaseName}.py`);
                    
                    if (!fs.existsSync(targetPath)) {
                        const code = `from task_scheduler.task import Task\nfrom pydantic import BaseModel, ConfigDict\n\nclass ${requestedClassName}Config(BaseModel):\n    model_config = ConfigDict(arbitrary_types_allowed=True)\n    pass\n\nclass ${requestedClassName}(Task):\n    def __init__(self, config: ${requestedClassName}Config, **kwargs):\n        super().__init__(**kwargs)\n        self.config = config\n\n    def execute(self, *args, session_id: str | int = 0,  **kwargs):\n        print(f"Executing custom task with config {self.config}")\n        return "Success"\n`;
                        fs.writeFileSync(targetPath, code);
                    }
                    
                    const doc = await vscode.workspace.openTextDocument(targetPath);
                    await vscode.window.showTextDocument(doc);
                    // trigger rescan so the new task appears
                    setTimeout(() => runScanner(), 1000);
                } else {
                    // Fallback block if the UI used the old way (it shouldn't anymore)
                    const fileName = await vscode.window.showInputBox({ prompt: 'Enter custom task file name (e.g. my_custom_task)', value: 'my_task' });
                    
                    if (fileName) {
                        const cleanName = fileName.replace('.py', '');
                        const className = cleanName.split('_').map(w => w.charAt(0).toUpperCase() + w.slice(1)).join('') + 'Task';
                        
                        const code = `from task_scheduler.task import Task\nfrom pydantic import BaseModel\n\nclass ${className}Config(BaseModel):\n    pass\n\nclass ${className}(Task):\n    def __init__(self, config: ${className}Config, **kwargs):\n        super().__init__(config, **kwargs)\n        self.config = config\n\n    def run(self):\n        print("Running custom task")\n`;
                        
                        const targetPath = path.join(effectiveLocalHub, projName, 'tasks', `${cleanName}.py`);
                        fs.mkdirSync(path.dirname(targetPath), { recursive: true });
                        if (!fs.existsSync(targetPath)) {
                            fs.writeFileSync(targetPath, code);
                        }
                        
                        const doc = await vscode.workspace.openTextDocument(targetPath);
                        await vscode.window.showTextDocument(doc);
                    }
                }
            }
        });
    });

    context.subscriptions.push(disposable);
}

export function deactivate() {}
