"""Render one frame of an exported Studio project.

The default action is an offline check. Only --action submit (or retry of an
uncertain submission) transmits references or can incur a charge. The provider
defaults to the project's Settings preference. SpicyAPI quotes are optional:
use --action quote, then submit with --ceiling to bind to that quote.

Create a reference image (SpicyAPI, Seedream 5.5). From text with Text-to-Image, or
from existing images with Edit by passing --input once per @image tag, in slot order:
  studio_render.py reference ASSET TAKE --state DIR --prompt "..." [--aspect 3:4]
  studio_render.py reference C01-W1 v1 --state DIR --input C01-F.png --prompt "Use @image1 for ..."

Without --project the original SpicyAPI packet form still works
(--manifest, --assets, --files from studio.py unpack).
"""
import argparse, json, os, re, sys
from pathlib import Path

from studio_providers import PREFERENCES, PROVIDERS, engine, require


def reference():
    parser = argparse.ArgumentParser(prog='studio_render.py reference',
                                     description='Create a reference image with SpicyAPI: text-to-image, or Edit with --input.')
    parser.add_argument('asset')
    parser.add_argument('take')
    parser.add_argument('--state', type=Path, required=True)
    parser.add_argument('--prompt')
    parser.add_argument('--input', action='append', type=Path, default=[],
                        help='Reference image for @imageN, repeat in slot order; switches to Seedream Edit')
    parser.add_argument('--aspect', default='3:4', help='3:4 suits character sheets, 16:9 locations')
    parser.add_argument('--resolution', default='2k')
    parser.add_argument('--action', default='check', choices=['check', 'submit', 'retry', 'resume'])
    parser.add_argument('--timeout', type=int, default=600)
    a = parser.parse_args(sys.argv[2:])
    # Asset IDs may contain hyphens (C01-F, Studio's R<uuid>); take IDs stay simple so
    # ref-ASSET-TAKE file names remain unambiguous.
    require(re.fullmatch('[A-Za-z0-9_-]+', a.asset), 'Use letters, digits, _ or - in the asset ID')
    require(re.fullmatch('[A-Za-z0-9_]+', a.take), 'Use a simple take ID')
    require(a.timeout > 0, 'Positive timeout required')
    print('Provider spicy · reference ·', a.action, file=sys.stderr)
    with engine.locked(a.state):
        PROVIDERS['spicy'].reference(a.asset, a)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('frame')
    parser.add_argument('take')
    parser.add_argument('--project', type=Path, required=True, help='Exported .studio.json')
    parser.add_argument('--state', type=Path, required=True, help='Private directory for receipts and outputs')
    parser.add_argument('--provider', choices=sorted(PROVIDERS))
    parser.add_argument('--action', default='check', choices=['check', 'quote', 'submit', 'retry', 'resume'])
    parser.add_argument('--model', help='Model name for nano or custom')
    parser.add_argument('--ceiling', help='SpicyAPI only, optional: bind to a saved quote and this maximum in USD')
    parser.add_argument('--timeout', type=int, default=600)
    a = parser.parse_args()
    for label in (a.frame, a.take):
        require(re.fullmatch('[A-Za-z0-9_]+', label), 'Use a simple frame or take ID')
    require(a.timeout > 0, 'Positive timeout required')
    project = json.loads(a.project.read_text(encoding='utf-8-sig'))
    require(project.get('format') == 'vns/1', 'Expected an exported Studio project')
    name = a.provider or PREFERENCES.get(project.get('provider'))
    require(name, 'The project preference is %r. Choose --provider.' % project.get('provider'))
    provider = PROVIDERS[name]
    require(a.action in provider.actions, name+' supports '+', '.join(provider.actions))
    require(not a.ceiling or name == 'spicy', 'Only SpicyAPI supports quotes')
    print('Provider', name, '·', a.action, file=sys.stderr)
    with engine.locked(a.state):
        provider.run(project, a.frame, a)


if __name__ == '__main__':
    os.umask(0o077)
    command = sys.argv[1] if len(sys.argv) > 1 else ''
    legacy = command != 'reference' and not any(x in ('-h', '--help', '--project') or x.startswith('--project=') for x in sys.argv[1:])
    try:
        # Without --project, keep the original SpicyAPI packet form (--manifest, --assets, --files).
        reference() if command == 'reference' else engine.main() if legacy else main()
    except (ValueError, TimeoutError) as exc:
        sys.exit(str(exc))
    except Exception as exc:
        sys.exit('Stopped: '+type(exc).__name__+' '+str(getattr(exc, 'code', '') or exc))
