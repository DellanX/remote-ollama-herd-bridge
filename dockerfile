FROM vastai/base-image:cuda-13.4.2-auto

ENV OLLAMA_HOST=0.0.0.0:11434

RUN apt-get update && \
    apt-get install -y openssh-server && \
    mkdir -p /var/run/sshd && \
    ssh-keygen -A

RUN curl -fsSL https://ollama.com/install.sh | sh

COPY startup.sh /startup.sh
RUN chmod +x /startup.sh

EXPOSE 22 11434

CMD ["/startup.sh"]