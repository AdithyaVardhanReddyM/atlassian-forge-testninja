# TestNinja step for Bitbucket Pipelines: tells TestNinja where a commit was deployed, or
# hands it the app builds of a mobile app.
FROM alpine:3.21
RUN apk add --no-cache bash curl jq zip
COPY pipe.sh /pipe.sh
COPY upload-build.sh /upload-build.sh
RUN chmod +x /pipe.sh /upload-build.sh
ENTRYPOINT ["/pipe.sh"]
