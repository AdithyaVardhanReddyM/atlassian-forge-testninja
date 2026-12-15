# TestNinja step for Bitbucket Pipelines: tells TestNinja where a commit was deployed.
FROM alpine:3.21
RUN apk add --no-cache bash curl jq
COPY pipe.sh /pipe.sh
RUN chmod +x /pipe.sh
ENTRYPOINT ["/pipe.sh"]
