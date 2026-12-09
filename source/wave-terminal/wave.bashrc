PS1='wave:\w\$ '
wave() {
    case "${1:-help}" in
        connect)
            shift
            if [ "$#" -eq 0 ]; then
                printf 'Use wave connect user@host or configure a wave-vm alias in %s\n' "$WAVE_SSH_CONFIG"
                if [ ! -s "$WAVE_SSH_CONFIG" ]; then return 2; fi
                set -- wave-vm
            fi
            if [ -s "$WAVE_SSH_CONFIG" ]; then
                ssh -F "$WAVE_SSH_CONFIG" "$@"
            else
                ssh "$@"
            fi
            ;;
        help) printf 'wave connect user@host    Open an SSH session\n';;
        *) printf 'Unknown command. Run wave help.\n' >&2; return 2;;
    esac
}
printf 'Wave Terminal\nLocal shell · wave connect user@host\n'
