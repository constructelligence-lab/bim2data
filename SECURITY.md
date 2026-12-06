# Security

bim2data parses files you give it (IFC, DXF, DWG) and writes only inside the output folder you choose.
The MCP server runs locally over stdio and its `sql_query` tool is read-only. Spreadsheet cells that start
with `=`, `+`, `-` or `@` are written as text to prevent formula injection.

Report vulnerabilities privately through GitHub's "Report a vulnerability" button on the Security tab
rather than a public issue.
