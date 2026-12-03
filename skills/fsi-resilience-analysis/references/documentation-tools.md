# Documentation-retrieval tools — candidates

This skill works without any documentation-retrieval tool. When one is
available, use it to confirm current AWS behaviour instead of recalling it.

Requirement: the tool must be able to (a) **search** the official AWS
documentation for a topic and (b) **read** a located page. Nothing in this
skill depends on a particular vendor, server or tool name.

Last verified 2026-10-14 — the status of each candidate and the tool names
below, against the sources at the end of this file.

## Candidates

| Candidate | Status | Hosting |
|---|---|---|
| AWS MCP Server | Preview | AWS-managed, remote |
| AWS Knowledge MCP Server | GA | AWS-managed, remote |
| A general web-retrieval tool provided by the host | — | Host-dependent |
| None | — | — |

## Choosing

Take the first one available: a configured MCP server, then a host
web-retrieval tool confined to `https://docs.aws.amazon.com/`, then none. When
several are configured, any one of them serves. **"None" is a supported state,
not an error**, and it is what to assume until a tool answers.

### AWS MCP Server

AWS-managed remote server that combines AWS API operations with documentation
and What's New posts. It carries IAM-based permissions and CloudTrail audit
logging, which matter when the review itself has to be auditable. In preview as
of the verified date. For setup see the repository under Sources.

### AWS Knowledge MCP Server

AWS-managed remote server at `https://knowledge-mcp.global.api.aws`. Generally
available as of the verified date. This skill needs two of its tools,
`search_documentation` and `read_documentation`; the others it exposes go
unused here. Treat the names as illustrative — any server that satisfies the
search-and-read requirement serves equally well.

Example configuration:

```json
{
  "mcpServers": {
    "aws-knowledge-mcp-server": {
      "type": "http",
      "url": "https://knowledge-mcp.global.api.aws"
    }
  }
}
```

### A general web-retrieval tool provided by the host

Any host-provided fetch or search tool reaches the same pages under
`https://docs.aws.amazon.com/`. Use this when no MCP server is configured.
Cite the URL of every page used.

### None

Retrieval is skipped, not substituted. Draw mitigations from
`references/mitigation-patterns.md`, which is a catalogue of patterns rather
than a documentation source, and record under *Assumptions and constraints* in
the summary report that AWS behaviour was not confirmed against current
documentation. Do not present a remembered configuration step as if it were
documented.

## Re-check this file, not the date

The awslabs MCP repository states that the Agent Toolkit for AWS is the
successor to the MCP servers, plugins and skills published there. The table
above is a snapshot: re-read the sources on each visit.

## Sources

- https://github.com/awslabs/mcp — repository README (Agent Toolkit for AWS as
  successor; AWS MCP Server in preview) and
  `src/aws-knowledge-mcp-server/README.md` (GA status; tool names)
