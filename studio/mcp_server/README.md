# AutoHMI-Open stdio MCP Server

Pure Python standard-library JSON-RPC 2.0 / MCP stdio server (zero external network dependencies), exposing 11 industrial HMI engineering tools (`inspect_project`, `import_whmi2`, `patch_whmi2`, `diff_bindings`, `export_whmi2`, `validate_address`, `verify_ebpro`, `list_drivers`, `audit_project`, `kb_query`, `plc_hmi_cross_check`).

## Client Configuration Example

```json
{
  "mcpServers": {
    "autohmi-open": {
      "command": "C:\\Path\\To\\AutoHMI-Open\\.venv\\Scripts\\python.exe",
      "args": [
        "C:\\Path\\To\\AutoHMI-Open\\studio\\mcp_server\\server.py"
      ]
    }
  }
}
```
