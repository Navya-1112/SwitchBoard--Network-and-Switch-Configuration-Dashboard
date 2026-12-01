from pathlib import Path
from typing import List, Dict, Any
from jinja2 import Environment, FileSystemLoader, TemplateError

# Use Path for robust Windows directory handling
TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"

env = Environment(
    loader=FileSystemLoader(str(TEMPLATE_DIR)),
    autoescape=False,
    trim_blocks=True,
    lstrip_blocks=True
)

class TemplateRenderError(Exception):
    pass

def render_template(template_name_or_str: str, context: Dict[str, Any]= None) -> str:
    context= context or {}
    template_file= TEMPLATE_DIR/ template_name_or_str

    try:
        if template_file.exists() or template_name_or_str.endswith(".j2"):
            template = env.get_template(template_name_or_str)
        else:
            template = env.from_string(template_name_or_str)
        return template.render(context)
    except TemplateError as e:
        raise TemplateRenderError (f"Failed to render template: {str(e)}") from e
    except Exception as e:
        raise TemplateRenderError(f"Unexpecrted error during template rendering: {str(e)}") from e

def render_to_command_list(template_name_or_str: str, context: Dict[str, Any]= None)-> List[str]:
    raw_rendered= render_template(template_name_or_str, context)
    commands= []

    for line in raw_rendered.splitlines():
        cleaned= line.strip()
        if cleaned and not cleaned.startswith('#') and not cleaned.startswith('!'):
            commands.append(cleaned)
            
    return commands