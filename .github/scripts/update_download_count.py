"""Count Windows installer downloads for the release GitHub marks as latest."""
from datetime import datetime,timezone
import json,os,re,subprocess
from pathlib import Path


def installer_downloads(release):
    total = 0
    for asset in release["assets"]:
        if re.fullmatch(r"UltraBarStudio-Setup-\d+\.\d+\.\d+\.exe", asset["name"]):
            count = asset["download_count"]
            if type(count) is not int or count < 0:
                raise ValueError("Invalid installer download count")
            total += count
    return total


def badge(total):
    right=max(44,len(str(total))*7+18);width=78+right;center=78+right/2
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="20" role="img" aria-label="Downloads: {total}"><title>Latest Studio installer downloads: {total}</title><rect width="78" height="20" fill="#292c38"/><rect x="78" width="{right}" height="20" fill="#b8adff"/><g font-family="Verdana,Arial,sans-serif" font-size="11" text-anchor="middle"><text x="39" y="14" fill="#fff">Downloads</text><text x="{center}" y="14" fill="#171923">{total}</text></g></svg>'''


def main():
    repo=os.environ['GITHUB_REPOSITORY']
    release = json.loads(subprocess.check_output(['gh', 'api', f'repos/{repo}/releases/latest']))
    total = installer_downloads(release)
    metadata=dict(installerDownloads=total,updatedAt=datetime.now(timezone.utc).isoformat(),releaseTag=release['tag_name'],scope='Windows installer downloads for the latest Studio release.')
    folder = Path(__file__).resolve().parents[2] / 'docs' / 'assets'
    (folder / 'downloads.svg').write_text(badge(total), encoding='utf-8')
    (folder / 'downloads.json').write_text(json.dumps(metadata, indent=2)+'\n', encoding='utf-8')



if __name__=='__main__':main()
