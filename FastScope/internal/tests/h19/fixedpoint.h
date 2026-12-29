/* Test-only SDK simulation, not MATLAB headers or implementation. */
typedef struct { int error; } SimStruct;
typedef int DTypeId;
typedef int int_T;
typedef double real_T;
typedef struct {double re,im;} creal_T;
typedef struct {float re,im;} creal32_T;
enum {SS_DOUBLE=0,SS_SINGLE=1,FXP_STORAGE_SCALEDDOUBLE=99};
static int ssGetDataTypeIsFxpFltApiCompat(SimStruct*s,DTypeId id){(void)s;return id>=10&&id<=18;}
static int ssGetDataTypeStorageContainCat(SimStruct*s,DTypeId id){(void)s;return id==15?FXP_STORAGE_SCALEDDOUBLE:0;}
static int ssGetDataTypeIsFixedPoint(SimStruct *s,DTypeId d){(void)s;return d>=10&&d<=18&&d!=15;}
static int ssGetDataTypeFxpWordLength(SimStruct *s,DTypeId d){(void)s;return d==10||d==11?1:d==12?12:d==13?64:d==16?128:d==17?129:32;}
static int ssGetDataTypeSize(SimStruct *s,DTypeId d){(void)s;return d==10||d==11?1:d==12?2:d==13||d==15?8:d==16?16:d==17||d==18?20:4;}
static int ssGetDataTypeFxpIsSigned(SimStruct *s,DTypeId d){(void)s;return d==12||d==13;}
static int ssGetDataTypeIsScalingTrivial(SimStruct *s,DTypeId d){(void)s;return d==10||d==14;}
static double ssFxpConvertToRealWorldValue(SimStruct *s,const void *v,size_t bytes,DTypeId id){
    int16_t i;uint32_t u;int64_t w;double d;
    if(bytes!=(size_t)ssGetDataTypeSize(s,id)){s->error=1;return 0;}
    if(id==10)return *(const uint8_t*)v;
    if(id==11)return *(const uint8_t*)v*.25+2.;
    if(id==12){memcpy(&i,v,2);return i*.125-.5;}
    if(id==14){memcpy(&u,v,4);return u;}
    if(id==13){memcpy(&w,v,8);return (double)w/16.;}
    if(id==15){memcpy(&d,v,8);return d;}
    if(id==16){uint64_t src[2];memcpy(src,v,16);return (double)src[1]*1152921504606846976.+(double)src[0]/16.;}
    s->error=1;return 0;
}
static int ssGetErrorStatus(SimStruct*s){return s->error;}
