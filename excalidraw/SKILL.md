# Excalidraw Diagram Generator

Generate architecture diagrams as `.excalidraw` files directly from codebase analysis.

## Quick Start

When users request architecture diagrams, system visualizations, or excalidraw files, Claude Code will:

1. Analyze the codebase (any language/framework)
2. Identify components, services, databases, APIs
3. Map relationships and data flows
4. Generate valid `.excalidraw` JSON with dynamic IDs and labels

## Critical Rules

**Never use diamond shapes** — they're broken in raw Excalidraw JSON. Use styled rectangles instead (coral for orchestrators, orange for decision points).

**Labels require two elements**: a shape with `boundElements` reference plus a separate text element with `containerId`. The `label` property doesn't work in raw JSON.

**Elbow arrows need three properties**: `"roughness": 0` for clean lines, `"roundness": null` for sharp corners, and `"elbowed": true` for 90-degree mode.

**Arrow edge calculations** must start/end at shape edges, not centers. Top edge: `(x + width/2, y)`, bottom: `(x + width/2, y + height)`, left: `(x, y + height/2)`, right: `(x + width, y + height/2)`.

## Workflow

1. **Analyze codebase** — look for package.json, Dockerfile, Terraform files, routes, controllers, DB models
2. **Plan layout** — typical vertical flow with rows at y: 100, 230, 380, 530, 680; columns at x: 100, 300, 500, 700, 900
3. **Generate elements** — create shapes with unique IDs, add boundElements and text
4. **Add connections** — calculate edge points, plan routes, create arrows
5. **Add grouping** — optional dashed rectangles for logical grouping
6. **Validate and write** — verify all labels have two elements, no duplicate IDs, arrows properly routed

## Default Color Palette

Frontend (`#a5d8ff`), Backend/API (`#d0bfff`), Database (`#b2f2bb`), Storage (`#ffec99`), AI/ML (`#e599f7`), External APIs (`#ffc9c9`), Orchestration (`#ffa8a8`), Message Queue (`#fff3bf`), Cache (`#ffe8cc`).

## Output

Save to `docs/architecture/` with descriptive filenames like `system-architecture.excalidraw`. Test by opening in https://excalidraw.com or VS Code extension.

## References

See the `references/` directory for detailed documentation:
- `arrows.md` - Arrow routing, edge calculations, bindings
- `colors.md` - Color palettes for different platforms (AWS, Azure, GCP, K8s)
- `examples.md` - Complete JSON examples and layout patterns
- `json-format.md` - Element types, required properties, text inside shapes
- `validation.md` - Checklists and common bug fixes
