FROM vastai/base-image:cuda-13.4.2-auto

ENV OLLAMA_HOST=0.0.0.0:11434

RUN apt-get update && \
    apt-get install -y openssh-server && \
    mkdir -p /var/run/sshd && \
    ssh-keygen -A

RUN curl -fsSL https://ollama.com/install.sh | sh

COPY start.sh /start.sh
RUN chmod +x /start.sh && \
    chown root:root /run/sshd && \
    chmod 700 /run/sshd

EXPOSE 22 11434

ENTRYPOINT ["/start.sh"]