github_dir=${BASH_SOURCE[0]%/*}
export PATH="$github_dir:$PATH"
export GH_PAGER=cat
export GH_BROWSER=false
PS1='github $ '
printf '%s\n' 'GitHub CLI' 'gh auth login --web   Sign in with a browser on your phone or Mac' 'gh repo view OWNER/REPO   View a repository after signing in' 'exit   Return to WaveOS'
