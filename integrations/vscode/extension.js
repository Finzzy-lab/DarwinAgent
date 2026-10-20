const vscode = require('vscode');
const cp = require('child_process');

function runDarwin(command, args, cwd, output) {
  const executable = vscode.workspace.getConfiguration('darwin').get('command', 'darwin');
  output.appendLine(`$ ${executable} ${args.join(' ')}`);
  const child = cp.spawn(executable, args, { cwd, shell: false });
  child.stdout.on('data', data => output.append(data.toString()));
  child.stderr.on('data', data => output.append(data.toString()));
  child.on('error', error => output.appendLine(`\nDarwin başlatılamadı: ${error.message}`));
  child.on('close', code => output.appendLine(`\n[Darwin exit_code=${code}]`));
}

function activate(context) {
  const output = vscode.window.createOutputChannel('Darwin Agent');
  const run = vscode.commands.registerCommand('darwin.runTask', () => {
    const editor = vscode.window.activeTextEditor;
    const selection = editor ? editor.document.getText(editor.selection) : '';
    const prompt = selection ? `Seçili kodu incele ve gerekli düzeltmeyi öner:\n${selection}` : undefined;
    vscode.window.showInputBox({ prompt: 'Darwin görevi', value: prompt || '' }).then(value => {
      if (value) runDarwin('', [value], vscode.workspace.workspaceFolders?.[0]?.uri.fsPath || process.cwd(), output);
    });
  });
  const analyze = vscode.commands.registerCommand('darwin.analyzeTask', () => {
    vscode.window.showInputBox({ prompt: 'Analiz edilecek görev' }).then(value => {
      if (value) runDarwin('', ['--analyze', value], vscode.workspace.workspaceFolders?.[0]?.uri.fsPath || process.cwd(), output);
    });
  });
  context.subscriptions.push(output, run, analyze);
}

function deactivate() {}
module.exports = { activate, deactivate };
