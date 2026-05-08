FROM postgres:16-alpine
RUN apk add --no-cache tar gzip dcron tini
COPY backup.sh /usr/local/bin/backup.sh
RUN chmod +x /usr/local/bin/backup.sh
COPY crontab /etc/crontabs/root
ENTRYPOINT ["/sbin/tini", "--"]
CMD ["crond", "-f", "-l", "8"]
