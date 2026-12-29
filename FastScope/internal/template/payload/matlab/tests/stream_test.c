/* cc -std=c99 -Wall -Wextra -Werror stream_test.c -o stream_test */
#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
typedef float real32_T;typedef double real_T;typedef uint8_t boolean_T;
typedef int8_t int8_T;typedef uint8_t uint8_T;
typedef int16_t int16_T;typedef uint16_t uint16_T;
typedef int32_t int32_T;typedef uint32_t uint32_T;
enum { SS_DOUBLE,SS_SINGLE,SS_BOOLEAN,SS_INT8,SS_UINT8,SS_INT16,SS_UINT16,SS_INT32,SS_UINT32 };
#include "../fs_record.h"
int main(void){
    Group g={0}; double buf[12],got[99],v[]={1e6,-1e6}; unsigned char gate[]={0,1};
    int16_t sw[]={-32768,32767};uint32_t large[]={0,4294967295u};float fs[]={1.5f,-2.25f};
    g.f=tmpfile();assert(g.f);g.cols=3;g.capacity=4;g.buf=buf;
    assert(fs_push(&g,v,SS_DOUBLE,0,1)==FS_OK && g.used==0); /* immediate first sample */
    assert(fs_push(&g,sw,SS_INT16,0,1)==FS_OK && g.used==1); /* preserve equal event times */
    assert(fs_push(&g,gate,SS_BOOLEAN,1,1)==FS_OK && g.used==2);
    assert(fs_push(&g,large,SS_UINT32,1.1,1)==FS_OK);
    assert(fs_push(&g,fs,SS_SINGLE,1.2,1)==FS_OK && g.used==0); /* full batch */
    assert(fs_push(&g,v,SS_DOUBLE,1.3,1.2)==FS_OK && g.used==0); /* wall time flush */
    assert(fs_push(&g,v,SS_DOUBLE,1.25,1.3)==FS_BACKWARD); /* no partial write */
    assert(fs_push(&g,v,SS_DOUBLE,2,1.21)==FS_OK && g.used==1);
    assert(fs_push(&g,v,-1,3,1.21)==FS_TYPE && g.used==1);
    assert(drain(&g));rewind(g.f);assert(fread(got,sizeof(double),99,g.f)==21);
    assert(got[0]==0 && got[1]==1e6 && got[2]==-1e6 && got[3]==0 && got[4]==-32768 && got[5]==32767);
    assert(got[6]==1 && got[7]==0 && got[8]==1 && got[11]==4294967295. && got[14]==-2.25);
    assert(got[18]==2 && got[20]==-1e6);assert(fclose(g.f)==0);
#if defined(__linux__)
    { Group full={0}; full.f=fopen("/dev/full","wb");assert(full.f);
      full.cols=3;full.buf=buf;full.capacity=4;
      assert(fs_push(&full,v,SS_DOUBLE,0,0)==FS_WRITE);
      fclose(full.f); }
#endif
    puts("PASS: stream rows, extrema, native scalar types, duplicate timestamps, monotone checks, batching and flush.");
    return 0;
}
