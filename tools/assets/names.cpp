// 与 CascLib 3.0 的 MNDX 读取部分一起编译，仅输出两个路径表。
int main(int argc,char** argv){
    if(argc!=3)return 1;
    FILE *f=fopen(argv[1],"rb");
    if(!f)return 2;
    fseek(f,0,SEEK_END);
    long n=ftell(f);rewind(f);
    BYTE* b=(BYTE*)malloc(n);
    if(n<108||!b||fread(b,1,n,f)!=(size_t)n||memcmp(b,"MNDX",4))return 3;
    fclose(f);
    FILE *o=fopen(argv[2],"wb");
    if(!o)return 4;
    for(int i=0;i<2;i++){
        TMndxMarFile mar;
        FILE_MAR_INFO info;
        memcpy(&info,b+48+20*i,20);
        if(info.MarDataOffset>n||info.MarDataSize>n-info.MarDataOffset||mar.LoadRootData(info,b,b+n))return 5;
        TMndxSearch search;search.SetSearchMask("",0);
        bool found=false;
        while(mar.DoSearch(&search,&found)==0 && found)
            fprintf(o,"%d\t%zu\t%.*s\n",i,(size_t)search.nIndex,(int)search.cchFoundPath,search.szFoundPath);
    }
    fclose(o);free(b);return 0;
}
