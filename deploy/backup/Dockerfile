FROM postgres:16-alpine
RUN apk add --no-cache aws-cli openssl tar
COPY backup.sh restore.sh verify-restore.sh loop.sh /scripts/
RUN chmod +x /scripts/*.sh
CMD ["/scripts/loop.sh"]
