"use strict";
// Webview Grid Widget — reusable extension skeleton (HOST side).
//
// Registers a WebviewView that renders a themeable NxM icon grid (see media/widget.js + widget.css).
// This file wires the view, feeds it configuration, and bridges the messages the widget posts back
// (a demo `cellActivated` handler you can replace with real command routing).
//
// This is deliberately BUILD-FREE plain JavaScript: press F5 (see .vscode/launch.json) and it runs.
// To reuse: copy this folder, rename the `gridWidget` ids in package.json AND here, then edit media/*.
const vscode = require("vscode");

function activate(context) {
  const provider = new GridWidgetViewProvider(context.extensionUri);
  context.subscriptions.push(
    vscode.window.registerWebviewViewProvider(GridWidgetViewProvider.viewType, provider, {
      // Keep the webview's DOM (and dragged position) alive when the view is hidden.
      webviewOptions: { retainContextWhenHidden: true },
    })
  );
}

function deactivate() {}

class GridWidgetViewProvider {
  constructor(extensionUri) {
    this.extensionUri = extensionUri;
  }

  resolveWebviewView(webviewView) {
    const webview = webviewView.webview;
    webview.options = {
      enableScripts: true,
      // Only allow the webview to load resources from media/ — everything else is denied by CSP.
      localResourceRoots: [vscode.Uri.joinPath(this.extensionUri, "media")],
    };
    webview.html = this.getHtml(webview);

    // BRIDGE: the widget posts a message when a cell is activated. Replace this handler with your own
    // routing — run a command, open a file, call an API, etc. `msg.index` / `msg.icon` identify the cell.
    webview.onDidReceiveMessage((msg) => {
      if (msg && msg.type === "cellActivated") {
        vscode.window.showInformationMessage(
          `Grid Widget: cell ${msg.index} (${msg.icon}) activated`
        );
      }
    });

    // Push new settings into the live webview when the user edits configuration.
    const sub = vscode.workspace.onDidChangeConfiguration((e) => {
      if (e.affectsConfiguration("gridWidget")) {
        webview.postMessage({ type: "config", config: readConfig() });
      }
    });
    webviewView.onDidDispose(() => sub.dispose());
  }

  getHtml(webview) {
    const nonce = getNonce();
    const cssUri = webview.asWebviewUri(
      vscode.Uri.joinPath(this.extensionUri, "media", "widget.css")
    );
    const jsUri = webview.asWebviewUri(
      vscode.Uri.joinPath(this.extensionUri, "media", "widget.js")
    );
    const config = JSON.stringify(readConfig());
    // Strict CSP: no external anything; scripts must carry the nonce; styles/images only from the
    // extension's own media/ (webview.cspSource).
    const csp = [
      "default-src 'none'",
      `img-src ${webview.cspSource}`,
      `style-src ${webview.cspSource}`,
      `script-src 'nonce-${nonce}'`,
    ].join("; ");
    return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta http-equiv="Content-Security-Policy" content="${csp}" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <link href="${cssUri}" rel="stylesheet" />
  <title>Grid Widget</title>
</head>
<body>
  <script nonce="${nonce}">window.GRID_CONFIG = ${config};</script>
  <script nonce="${nonce}" src="${jsUri}"></script>
</body>
</html>`;
  }
}
GridWidgetViewProvider.viewType = "gridWidget.view";

// Read the widget's settings (see package.json `contributes.configuration`). Central so the initial
// HTML and the live `onDidChangeConfiguration` push stay in sync.
function readConfig() {
  const c = vscode.workspace.getConfiguration("gridWidget");
  return {
    title: c.get("title", "grid_widget"),
    columns: c.get("columns", 4),
    rows: c.get("rows", 4),
    draggable: c.get("draggable", true),
  };
}

function getNonce() {
  let text = "";
  const chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789";
  for (let i = 0; i < 32; i++) text += chars.charAt(Math.floor(Math.random() * chars.length));
  return text;
}

module.exports = { activate, deactivate };
